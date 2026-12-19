// Verificación del JWT de Cloudflare Access (defensa en profundidad: Access ya protege el dominio).
import { createRemoteJWKSet, jwtVerify } from "jose";

let jwks: ReturnType<typeof createRemoteJWKSet> | null = null;

export type AuthEnv = { ACCESS_TEAM_DOMAIN?: string; ACCESS_AUD?: string };

export type AuthResult = { user: string | null; reason?: string };

/** Devuelve el email autenticado, o user null con el motivo (para que el 401 diga qué revisar). */
export async function verifyAccess(req: Request, env: AuthEnv): Promise<AuthResult> {
  const token = req.headers.get("cf-access-jwt-assertion");
  if (!token) return { user: null, reason: "la petición no trae token de Access: la aplicación de Access no cubre este dominio" };
  if (!env.ACCESS_TEAM_DOMAIN || !env.ACCESS_AUD) {
    // Sin configuración no podemos validar firma: solo aceptamos el header (modo desarrollo).
    return { user: req.headers.get("cf-access-authenticated-user-email") ?? "sin-verificar" };
  }
  const issuer = `https://${env.ACCESS_TEAM_DOMAIN}`;
  jwks ??= createRemoteJWKSet(new URL(`${issuer}/cdn-cgi/access/certs`));
  try {
    const { payload } = await jwtVerify(token, jwks, { issuer, audience: env.ACCESS_AUD });
    return { user: (payload.email as string) ?? "access" };
  } catch (e) {
    let claims = "";
    try {
      const c = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      claims = ` · AUD del token: ${[c.aud].flat().join(", ")} · emisor: ${c.iss}`;
    } catch { /* token ilegible */ }
    return { user: null, reason: `token de Access rechazado (${(e as Error).message})${claims}` };
  }
}
