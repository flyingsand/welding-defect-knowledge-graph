<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { getProjects, createProject, deleteProject, initWeldingDemo, initInteractiveDemo } from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'

const router = useRouter()
const projects = ref<any[]>([])
const showDialog = ref(false)
const newProject = ref({ name: '', description: '', schema_def: '' })
const loading = ref(false)
const demoLoading = ref(false)
const interactiveLoading = ref(false)

async function loadProjects() {
  loading.value = true
  try {
    const res = await getProjects()
    projects.value = res.data
  } catch (e) {
    ElMessage.error('加载项目列表失败')
  } finally {
    loading.value = false
  }
}

async function handleCreate() {
  if (!newProject.value.name.trim()) {
    ElMessage.warning('请输入项目名称')
    return
  }
  try {
    const res = await createProject(newProject.value)
    ElMessage.success('项目创建成功')
    showDialog.value = false
    newProject.value = { name: '', description: '', schema_def: '' }
    router.push({ name: 'project', params: { id: res.data.id } })
  } catch (e) {
    ElMessage.error('创建项目失败')
  }
}

async function handleInitDemo() {
  demoLoading.value = true
  try {
    const res = await initWeldingDemo()
    ElMessage.success(`焊接缺陷 Demo 已就绪：${res.data.node_count} 个实体，${res.data.edge_count} 条关系`)
    await loadProjects()
    router.push({ name: 'project', params: { id: res.data.project_id } })
  } catch (e: any) {
    ElMessage.error('初始化 Demo 失败：' + (e.response?.data?.error || e.message))
  } finally {
    demoLoading.value = false
  }
}

async function handleInteractiveDemo() {
  interactiveLoading.value = true
  try {
    await initInteractiveDemo()
    await loadProjects()
    router.push({ name: 'interactive-demo' })
  } catch (e: any) {
    ElMessage.error('初始化交互 Demo 失败：' + (e.response?.data?.error || e.message))
  } finally {
    interactiveLoading.value = false
  }
}

async function handleDelete(id: string) {
  try {
    await ElMessageBox.confirm('确定要删除该项目吗？所有图谱数据将被清除。', '确认删除', {
      type: 'warning',
    })
    await deleteProject(id)
    ElMessage.success('项目已删除')
    loadProjects()
  } catch (e) {
    // cancelled
  }
}

function openProject(id: string) {
  router.push({ name: 'project', params: { id } })
}

onMounted(loadProjects)
</script>

<template>
  <div class="home-page">
    <!-- Header -->
    <div class="header">
      <div class="header-inner">
        <div class="logo-area">
          <el-icon :size="32" color="#fff"><Share /></el-icon>
          <h1>焊接缺陷检测知识图谱平台</h1>
        </div>
        <p class="subtitle">围绕缺陷类别、焊点图片、200ms 电压/电流/声音波形和检测方法构建可视化图谱</p>
      </div>
    </div>

    <!-- Content -->
    <div class="page-container">
      <div class="toolbar">
        <el-button type="primary" size="large" @click="showDialog = true">
          <el-icon><Plus /></el-icon>
          新建项目
        </el-button>
        <el-button type="success" size="large" :loading="demoLoading" @click="handleInitDemo">
          <el-icon><DataAnalysis /></el-icon>
          打开焊接 Demo
        </el-button>
        <el-button type="warning" size="large" :loading="interactiveLoading" @click="handleInteractiveDemo">
          <el-icon><Connection /></el-icon>
          打开多信号检查器 Demo
        </el-button>
        <el-button @click="loadProjects" size="large">
          <el-icon><Refresh /></el-icon>
          刷新
        </el-button>
      </div>

      <div v-loading="loading" class="project-grid">
        <div
          v-for="p in projects"
          :key="p.id"
          class="project-card"
          @click="openProject(p.id)"
        >
          <div class="card-header">
            <el-icon :size="24" color="#409eff"><Share /></el-icon>
            <h3>{{ p.name }}</h3>
          </div>
          <p class="card-desc">{{ p.description || '暂无描述' }}</p>
          <div class="card-footer">
            <span class="card-time">{{ p.created_at?.slice(0, 10) }}</span>
            <el-button
              type="danger"
              text
              size="small"
              @click.stop="handleDelete(p.id)"
            >
              <el-icon><Delete /></el-icon>
              删除
            </el-button>
          </div>
        </div>

        <div v-if="!loading && projects.length === 0" class="empty-state">
          <el-icon :size="64" color="#c0c4cc"><FolderOpened /></el-icon>
          <p>暂无项目，点击「打开焊接 Demo」载入内置样例</p>
        </div>
      </div>
    </div>

    <!-- Create Dialog -->
    <el-dialog v-model="showDialog" title="新建知识图谱项目" width="560px">
      <el-form label-position="top">
        <el-form-item label="项目名称" required>
          <el-input v-model="newProject.name" placeholder="例如：焊接缺陷检测知识图谱" />
        </el-form-item>
        <el-form-item label="项目描述">
          <el-input
            v-model="newProject.description"
            type="textarea"
            :rows="2"
            placeholder="简要描述该图谱的内容"
          />
        </el-form-item>
        <el-form-item label="图谱定义说明（可选）">
          <el-input
            v-model="newProject.schema_def"
            type="textarea"
            :rows="4"
            placeholder="定义需要提取的实体类型和关系类型，例如：&#10;实体类型：WeldingDefect、Sample、DataType、Checker、ProcessFactor、Feature&#10;关系类型：BELONGS_TO、HAS_IMAGE、HAS_SIGNAL、FEEDS_CHECKER、SIGNALS_TO、MAY_CAUSE"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showDialog = false">取消</el-button>
        <el-button type="primary" @click="handleCreate">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.home-page {
  min-height: 100vh;
}

.header {
  background: linear-gradient(135deg, #153f3f 0%, #28666e 100%);
  padding: 48px 20px;
  text-align: center;
  color: #fff;
}

.header-inner {
  max-width: 800px;
  margin: 0 auto;
}

.logo-area {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  margin-bottom: 12px;
}

.logo-area h1 {
  font-size: 32px;
  font-weight: 700;
  color: #fff;
}

.subtitle {
  font-size: 16px;
  opacity: 0.9;
}

.page-container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 24px 20px;
}

.toolbar {
  display: flex;
  gap: 12px;
  margin-bottom: 24px;
}

.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 20px;
  min-height: 200px;
}

.project-card {
  background: #fff;
  border-radius: 8px;
  padding: 24px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  cursor: pointer;
  transition: all 0.3s;
  border: 2px solid transparent;
}

.project-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
  border-color: #409eff;
}

.card-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.card-header h3 {
  font-size: 18px;
  font-weight: 600;
}

.card-desc {
  color: #909399;
  font-size: 14px;
  margin-bottom: 16px;
  line-height: 1.5;
}

.card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-time {
  color: #c0c4cc;
  font-size: 13px;
}

.empty-state {
  grid-column: 1 / -1;
  text-align: center;
  padding: 60px 20px;
}

.empty-state p {
  margin-top: 16px;
  color: #909399;
  font-size: 16px;
}
</style>
