import { Environment } from './environment.model';

/** Replaces environment.ts during `ng serve` (see fileReplacements in angular.json). */
export const environment: Environment = {
  apiBaseUrl: 'http://localhost:8000/api/v1',
};
