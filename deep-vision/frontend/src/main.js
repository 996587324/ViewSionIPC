import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import 'element-plus/dist/index.css'
import { ArrowDown, Box, Camera, Close, Connection, DataAnalysis, DataBoard, Delete, Download, Edit, Files, Folder, Grid, House, List, MagicStick, Monitor, PictureRounded, Plus, Refresh, RefreshLeft, RefreshRight, Setting, Timer, Upload, VideoCamera, VideoPause, VideoPlay, View } from "@element-plus/icons-vue"
const ElementPlusIconsVue = { ArrowDown, Box, Camera, Close, Connection, DataAnalysis, DataBoard, Delete, Download, Edit, Files, Folder, Grid, House, List, MagicStick, Monitor, PictureRounded, Plus, Refresh, RefreshLeft, RefreshRight, Setting, Timer, Upload, VideoCamera, VideoPause, VideoPlay, View }

import App from './App.vue'
const Home = () => import('./views/Home.vue')
const Annotation = () => import('./views/Annotation.vue')
const Dataset = () => import('./views/Dataset.vue')
const Training = () => import('./views/Training.vue')
const Inference = () => import('./views/Inference.vue')
const ModelHub = () => import('./views/ModelHub.vue')
const Workcells = () => import('./views/Workcells.vue')

// 路由配置
const routes = [
  { path: '/', component: Home },
  { path: '/annotation', component: Annotation },
  { path: '/dataset', component: Dataset },
  { path: '/training', component: Training },
  { path: '/inference', component: Inference },
  { path: '/models', component: ModelHub },
  { path: '/workcells', component: Workcells }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

const app = createApp(App)

// 注册Element Plus图标
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}


app.use(router)

app.mount('#app')
