"""Local smoke checks against the running course platform. Leaves test queries in a new guest session."""
import json
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8094/api/"


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def main():
    first, other = client(), client()
    passed = []

    def check(key, condition):
        if not condition:
            raise AssertionError(key)
        passed.append(key)

    def request(path, payload=None, browser=first, expect=200):
        body = json.dumps(payload).encode() if payload is not None else None
        try:
            req = Request(BASE + path, body, headers={"Content-Type": "application/json"})
            with browser.open(req, timeout=150) as r:
                if r.status != expect:
                    raise AssertionError(f"Expected HTTP {expect} for {path}")
                return json.load(r)
        except HTTPError as exc:
            if exc.code != expect:
                raise
            return exc.code

    def ask(text, mode="planned", **kwargs):
        return request("ask", dict(lab=3, dataset="auto", mode=mode, question=text, **kwargs))

    view = request("dialogue/overview")
    check("quality", view["graph"]["records"] == 210 and len(view["quality"]) == 7)
    check("benchmark", view["evaluation"]["total"] == 48)
    check("paraphrases", set(view["robustness"]) == {"guided", "planned", "cues_only"})
    check("paired_comparison", view["generalization"]["challenge"] == 48 and
          set(view["generalization"]["methods"]) == {"planned", "semantic", "adaptive", "cues_only"})
    query = "癫痫相关标题出现了哪些检查？"
    exam = ask(query)
    check("auto_graph", sorted(exam["rows"]) == [["基因检测", "A0323"], ["脑电图", "A0322"]])
    check("sources", set(exam["sources"]) == {"A0322", "A0323"})
    check("model", exam["usage"]["total_tokens"] > 0)
    direct_rule = ask(query, "adaptive")
    check("adaptive_rule", direct_rule["route"] == "rule" and not direct_rule["usage"]
          and "model" not in direct_rule and sorted(direct_rule["rows"]) == sorted(exam["rows"]))
    indirect = ask("光看题目，问消化不良的人还说过自己有什么不舒服的地方？", "adaptive")
    check("adaptive_model", indirect["route"] == "model" and indirect["decision"] == "列举症状"
          and len(indirect["rows"]) == 5 and indirect["usage"]["total_tokens"] > 0)
    stored = request(f"history/{indirect['record_id']}")["result"]
    check("adaptive_history", all(stored[k] == indirect[k] for k in ("route", "decision", "rows", "sources", "usage")))
    choice = ask(query, "semantic")
    check("semantic", choice["decision"] == "列举检查" and sorted(choice["rows"]) == sorted(exam["rows"]))
    for text in ("感冒了想吃点药，一次吃多少才合适？", "人怎么就会得胃炎呢，通常是什么引起的？"):
        refusal = ask(text, "adaptive")
        check("scope_" + ("cause" if "胃炎" in text else "dose"),
              refusal["status"] == "abstain" and not refusal["rows"] and "model" not in refusal)
    guided = ask("请列出高血压标题涉及的检查。", "guided")
    check("guided", sorted(guided["rows"]) == [["心电图", "A1549"], ["血压测定", "A1212"]])
    request("ask", dict(lab=3, dataset="reference", mode="guided", question=query), expect=422)
    request("ask", dict(lab=3, dataset="auto", backend="neo4j", question=query), expect=400)
    passed.append("dataset_constraints")
    check("aggregate", ask("糖尿病的相关指标有几种？")["rows"] == [[3]])
    multi = ask("先找提及脸红的疾病，再查这些病名相关的检查。")
    check("multi_hop", sorted(multi["rows"]) ==
          [["心电图", "A1549", "A0015"], ["血压测定", "A1212", "A0015"]])
    check("both_hops", sorted(multi["sources"]) == ["A0015", "A1212", "A1549"])
    check("rule", sorted(ask(query, "keyword")["rows"]) == sorted(exam["rows"]))
    abstain = ask("高血压应该挂什么科？")
    check("abstain", abstain["status"] == "abstain" and not abstain["rows"] and "model" not in abstain)
    path = f"history/{multi['record_id']}"
    old = request(path)["result"]
    check("history", old["sources"] == multi["sources"] and old["dataset"] == "auto")
    check("isolation", request(path, browser=other, expect=404) == 404)
    for db in ("tugraph", "neo4j"):
        reference = request("ask", dict(lab=3, backend=db, mode="keyword", question="高血压有哪些症状？"))
        check("reference_" + db, reference["dataset"] == "reference" and
              sorted(reference["rows"]) == [["头晕", "Q015"], ["脸红", "Q015"]])
    report = {"passed": passed, "count": len(passed)}
    (HERE / "service_checks.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    print(report)


if __name__ == "__main__":
    main()
