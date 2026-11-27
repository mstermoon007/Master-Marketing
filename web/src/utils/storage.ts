export const TOKEN_KEY = 'jinribao_web_token'
export const WORKSPACE_KEY = 'jinribao_web_workspace'
export const TEAM_KEY = 'jinribao_web_team'

export function clearWebSession(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(WORKSPACE_KEY)
  localStorage.removeItem(TEAM_KEY)
}
