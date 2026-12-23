/** Values here are shipped to the browser, so they must never contain secrets. */
export interface Environment {
  readonly apiBaseUrl: string;
}
