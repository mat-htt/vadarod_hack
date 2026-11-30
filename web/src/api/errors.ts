import type { ApiErrorBody } from './types'

/** Ошибка, которую можно показать пользователю как есть. */
export class ApiError extends Error {
  readonly code: string

  constructor(code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

export const NETWORK_ERROR_TEXT =
  'Нет связи с агентом. Проверьте, что сервер агента запущен (порт 8000), и попробуйте ещё раз.'

function isErrorBody(x: unknown): x is ApiErrorBody {
  if (typeof x !== 'object' || x === null || !('error' in x)) return false
  const e = (x as { error: unknown }).error
  return typeof e === 'object' && e !== null && 'code' in e && 'message' in e
}

/** Превращает неуспешный HTTP-ответ в ApiError с понятным текстом. */
export async function errorFromResponse(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json()
    if (isErrorBody(body)) return new ApiError(body.error.code, body.error.message)
  } catch {
    // тело не JSON — например, прокси Vite не достучался до агента
  }
  if (res.status >= 500) {
    return new ApiError(
      'AGENT_UNAVAILABLE',
      `Агент не отвечает (ошибка ${res.status}). Проверьте, что сервер агента запущен (порт 8000), и попробуйте ещё раз.`,
    )
  }
  return new ApiError('HTTP_' + res.status, `Запрос не выполнен (ошибка ${res.status}).`)
}

/** Любую ошибку приводит к ApiError: сетевые сбои fetch — к понятному тексту. */
export function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e
  if (e instanceof DOMException && e.name === 'AbortError') return new ApiError('ABORTED', 'Запрос отменён.')
  if (e instanceof TypeError) return new ApiError('NETWORK', NETWORK_ERROR_TEXT)
  return new ApiError('UNKNOWN', 'Что-то пошло не так. Попробуйте ещё раз.')
}
