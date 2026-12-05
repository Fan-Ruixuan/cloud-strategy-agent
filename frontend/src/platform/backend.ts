type RuntimeEnv = Record<string, unknown>

export const platformFunctionMiddleware = []

export function preparePlatformRuntime(
  _request: Request,
  _env?: RuntimeEnv,
) {
}

export async function handlePlatformRequest(
  _request: Request,
  _env?: RuntimeEnv,
): Promise<Response | undefined> {
  return undefined
}

export async function transformPlatformResponse(
  response: Response,
  _request: Request,
  _env?: RuntimeEnv,
): Promise<Response> {
  return response
}

export function clearPlatformRuntime() {
}
