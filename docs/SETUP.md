# Puesta en marcha

Ninguna clave va en el repositorio. Todas viven en **GitHub → Settings → Secrets and variables → Actions** o en Cloudflare.

## 1. GitHub (secretos del repo)

| Secreto | De dónde sale | Lo usa |
|---|---|---|
| `DATABASE_URL` | Neon → proyecto `raspy-mud-88634936` → Connect → rama production, rol `neondb_owner`, *pooled* | run-engine, load-history, deploy (Worker) |
| `CLOUDFLARE_API_TOKEN` | Cloudflare → My Profile → API Tokens → plantilla **Edit Cloudflare Workers** | deploy-worker |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare → Workers & Pages → panel derecho "Account ID" | deploy-worker |
| `DATABASE_URL_WORKER` (opcional) | Un rol de Neon con menos permisos para el portal | deploy-worker |

Variables opcionales (no secretas): `BET_BOOKS` (ej. `bet365,betano,codere`), `KELLY_FRACTION`, `KELLY_CAP`.

## 2. Base de datos

`db/001_init_schema.sql` ya está aplicado. Aplicar `db/002_engine_support.sql` una vez (solo agrega columnas y tablas).

## 3. Primer arranque

1. Actions → **Cargar históricos** → Run workflow.
2. Esperar a que n8n traiga cuotas (o correrlo a mano).
3. Actions → **Motor de señales** → Run workflow con *dry_run* marcado; revisar el log.
4. Revisar en el log los "equipo sin histórico" y agregar alias, por ejemplo:
   `INSERT INTO team_aliases VALUES ('Manchester United', 'Man United');`

## 4. Cloudflare

1. Con los secretos puestos, cualquier push a `main` que toque `api/` o `web/` despliega el Worker `betting-ops`.
2. Zero Trust → Access → Applications → **Self-hosted**: dominio `betting-ops.<tu-subdominio>.workers.dev` (o tu dominio), política *Allow* solo a tu correo.
3. Copiar el **Application Audience (AUD) tag** y el *team domain* (`<equipo>.cloudflareaccess.com`) a `ACCESS_AUD` y `ACCESS_TEAM_DOMAIN` en `api/wrangler.jsonc`.

## 5. Desarrollo local (opcional)

```
cd api && cp .dev.vars.example .dev.vars   # pon tu DATABASE_URL
npm install && npm run dev
```
