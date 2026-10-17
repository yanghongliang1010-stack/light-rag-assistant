/** Public assets follow the configured Vite base in development and the FastAPI static build. */
export const dashboardAsset=name=>(import.meta.env?.BASE_URL||'/static/')+'dashboard/'+name;
