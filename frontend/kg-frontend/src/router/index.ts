import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('../views/HomeView.vue'),
    },
    {
      path: '/project/:id',
      name: 'project',
      component: () => import('../views/ProjectView.vue'),
    },
    {
      path: '/demo/interactive',
      name: 'interactive-demo',
      component: () => import('../views/InteractiveDemoView.vue'),
    },
    {
      path: '/project/:id/diagnosis',
      name: 'diagnosis-workbench',
      component: () => import('../views/DiagnosisView.vue'),
    },
  ],
})

export default router
