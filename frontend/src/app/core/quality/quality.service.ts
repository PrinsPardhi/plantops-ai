import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { ApiService } from '../api/api.service';
import { QualityOverview } from './quality.model';

@Injectable({ providedIn: 'root' })
export class QualityService {
  private readonly api = inject(ApiService);

  rate(traceId: string, isHelpful: boolean): Observable<void> {
    return this.api.post<void>('/feedback', { trace_id: traceId, is_helpful: isHelpful });
  }

  getOverview(): Observable<QualityOverview> {
    return this.api.get<QualityOverview>('/quality');
  }
}
