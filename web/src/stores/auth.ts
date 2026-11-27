import { defineStore } from 'pinia'
import { getToken } from '../api/client'
import { clearWebSession } from '../utils/storage'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: getToken(),
  }),
  getters: {
    loggedIn: (state) => Boolean(state.token),
  },
  actions: {
    setToken(token: string) {
      this.token = token
    },
    logout() {
      this.token = ''
      clearWebSession()
    },
  },
})
