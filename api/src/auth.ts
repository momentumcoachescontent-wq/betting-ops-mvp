// Verificación del JWT de Cloudflare Access (defensa en profundidad: Access ya protege el dominio).
import { createRemoteJWKSet, jwtVerify } from "jose";

let jwks: ReturnType<typeof createRemoteJWKSet> | null = null;

export type AuthEnv = { ACCESS_TEAM_DOMAIN?: string; ACCESS_AUD?: string };

/** Devuelve el email autenticado, o null si la petición no viene de Access. */
export async function verifyAccess(req: Request, env: AuthEnv): Promise<string | null> {
  const token = req.headers.get("cf-access-jwt-assertion");
  if (!token) return null;
  if (!env.ACCESS_TEAM_DOMAIN || !env.ACCESS_AUD) {
    // Sin configuración no podemos validar firma: solo aceptamos el header (modo desarrollo).
    return req.headers.get("cf-access-authenticated-user-email") ?? "sin-verificar";
  }
  const issuer = `https://${env.ACCESS_TEAM_DOMAIN}`;
  jwks ??= createRemoteJWKSet(new URL(`${issuer}/cdn-cgi/access/certs`));
  try {
    const { payload } = await jwtVerify(token, jwks, { issuer, audience: env.ACCESS_AUD });
    return (payload.email as string) ?? "access";
  } catch {
    return null;
  }
}
