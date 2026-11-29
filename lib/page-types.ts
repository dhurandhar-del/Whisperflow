/** Page props without relying on generated types (typecheck runs before build). */
export type SearchParams = Promise<Record<string, string | string[] | undefined>>;
export type Params<K extends string> = Promise<Record<K, string>>;
