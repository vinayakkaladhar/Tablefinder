/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Where the API lives. Defaults to /api (the dev-server proxy). */
  readonly VITE_API_BASE_URL?: string
}
