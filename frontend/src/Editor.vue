<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessageBox, ElMessage } from 'element-plus'
import { api, warn } from './api'
const state = ref<Record<string, string[][]>>({ Drug: [], Reaction: [], links: [] })
const kind = ref('Drug'),
  value = ref(''),
  drug = ref(''),
  reaction = ref(''),
  note = ref('')
const busy = ref(false)
const labels: Record<string, string> = { Drug: '药品', Reaction: '反应' }
async function edit(action: string, key?: string, target?: string, text = '', label = 'Drug') {
  if (busy.value) return
  try {
    if (['remove', 'unlink'].includes(action))
      await ElMessageBox.confirm('确认删除所选练习数据？', '删除确认', {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    if (['rename', 'note'].includes(action)) {
      const reply = await ElMessageBox.prompt('请输入新内容', '修改练习数据', {
        inputValue: text,
        confirmButtonText: '保存',
        cancelButtonText: '取消',
      })
      text = reply.value
    }
    busy.value = true
    state.value = await api('workspace', { action, key, target, value: text, kind: label })
    value.value = ''
    note.value = ''
    if (action === 'remove') {
      drug.value = ''
      reaction.value = ''
    }
    ElMessage.success('已保存到练习图')
  } catch (e) {
    if (e instanceof Error) warn(e)
  } finally {
    busy.value = false
  }
}
onMounted(async () => {
  try {
    state.value = await api('workspace')
  } catch (e) {
    warn(e)
  }
})
</script>
<template>
  <h3>个人练习图</h3>
  <p>新增药品和反应节点后，可建立关联并编辑备注。练习图与 SIDER 样本分开保存。</p>
  <form class="controls" @submit.prevent="edit('create', undefined, undefined, value, kind)">
    <el-select v-model="kind"
      ><el-option label="药品" value="Drug" /><el-option label="反应" value="Reaction"
    /></el-select>
    <el-input v-model="value" maxlength="80" placeholder="实体名称" /><el-button
      type="primary"
      native-type="submit"
      :disabled="busy || !value.trim()"
      >新增节点</el-button
    >
  </form>
  <div class="twocol">
    <div v-for="(label, k) in labels" :key="k">
      <h4>{{ label }} · {{ state[k].length }}</h4>
      <div class="line" v-for="r in state[k]" :key="r[0]">
        <span>{{ r[1] }}</span>
        <button @click="edit('rename', r[0], undefined, r[1], String(k))">改名</button>
        <button @click="edit('remove', r[0], undefined, '', String(k))">删除</button>
      </div>
    </div>
  </div>
  <form class="controls" @submit.prevent="edit('link', drug, reaction, note)">
    <el-select v-model="drug" placeholder="选择药品"
      ><el-option v-for="r in state.Drug" :key="r[0]" :value="r[0]" :label="r[1]"
    /></el-select>
    <el-select v-model="reaction" placeholder="选择反应"
      ><el-option v-for="r in state.Reaction" :key="r[0]" :value="r[0]" :label="r[1]"
    /></el-select>
    <el-input v-model="note" placeholder="关联备注" maxlength="80" />
    <el-button native-type="submit" type="primary" :disabled="busy || !drug || !reaction"
      >新增关联</el-button
    >
  </form>
  <div class="line" v-for="r in state.links" :key="r[0] + r[1]">
    <span>{{ r[3] }} → {{ r[4] }}　{{ r[2] }}</span>
    <button @click="edit('note', r[0], r[1], r[2])">编辑备注</button
    ><button @click="edit('unlink', r[0], r[1])">删除关联</button>
  </div>
</template>
