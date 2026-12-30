import { createRouter, createWebHistory } from 'vue-router'
import { auth } from './auth'

const routes = [
  { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('./layouts/MainLayout.vue'),
    children: [
      { path: '', name: 'home', component: () => import('./views/HomeView.vue') },
      { path: 'app/:app', name: 'app', component: () => import('./views/GenericView.vue'), props: true },
      { path: 'admin', name: 'admin', component: () => import('./views/AdminView.vue') },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  if (!to.meta.public && !auth.loggedIn) return { name: 'login', query: { next: to.fullPath } }
  if (to.name === 'login' && auth.loggedIn) return { name: 'home' }
})

export default router
