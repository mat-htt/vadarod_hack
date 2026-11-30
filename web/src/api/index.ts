import type { AgentApi } from './client'
import { httpApi } from './http'
import { mockApi } from './mock'

export const isMock = import.meta.env.VITE_MOCK === '1'

export const api: AgentApi = isMock ? mockApi : httpApi

export type { AgentApi } from './client'
export { ApiError, toApiError } from './errors'
export * from './types'
