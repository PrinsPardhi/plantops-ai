import { DatePipe } from '@angular/common';
import { Component, computed, inject, Signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { catchError, Observable, of } from 'rxjs';
import { DOCUMENT_STATUS_LABELS } from '../../core/documents/document.model';
import { DocumentService } from '../../core/documents/document.service';
import { HealthService } from '../../core/health/health.service';
import { QualityService } from '../../core/quality/quality.service';
import { Icon, IconName } from '../../shared/ui/icon/icon';
import { PageHeader } from '../../shared/ui/page-header/page-header';
import { StatusBadge } from '../../shared/ui/status-badge/status-badge';

const RECENT_DOCUMENTS = 5;
const NO_VALUE = '–';

interface Workspace {
  readonly name: string;
  readonly description: string;
  readonly path: string;
  readonly icon: IconName;
}

interface Tile {
  readonly label: string;
  readonly value: string;
  readonly note: string;
}

@Component({
  selector: 'app-dashboard',
  imports: [DatePipe, Icon, PageHeader, RouterLink, StatusBadge],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.scss',
})
export class Dashboard {
  protected readonly apiStatus = inject(HealthService).status;
  protected readonly statusLabels = DOCUMENT_STATUS_LABELS;

  private readonly documents = loadOnce(inject(DocumentService).list());
  private readonly quality = loadOnce(inject(QualityService).getOverview());

  protected readonly recentDocuments = computed(
    () => this.documents()?.items.slice(0, RECENT_DOCUMENTS) ?? [],
  );
  protected readonly emptyText = computed(() =>
    this.documents() ? 'No documents have been uploaded yet.' : explainMissing(this.documents()),
  );
  protected readonly tiles = computed(() => [
    ...this.getDocumentTiles(),
    ...this.getQualityTiles(),
  ]);

  protected readonly workspaces: readonly Workspace[] = [
    {
      name: 'Chat',
      description: 'Ask questions about equipment, procedures and incidents.',
      path: '/chat',
      icon: 'chat',
    },
    {
      name: 'Agents',
      description: 'Let several agents investigate a question or prepare a task.',
      path: '/agents',
      icon: 'agents',
    },
    {
      name: 'Documents',
      description: 'Manage manuals, procedures and maintenance records.',
      path: '/documents',
      icon: 'documents',
    },
    {
      name: 'Analytics',
      description: 'See how good the search and the answers are.',
      path: '/analytics',
      icon: 'analytics',
    },
  ];

  private getDocumentTiles(): readonly Tile[] {
    const list = this.documents();
    if (!list) {
      const note = explainMissing(list);
      return ['Documents', 'Graph facts'].map((label) => ({ label, value: NO_VALUE, note }));
    }
    const ready = list.items.filter((document) => document.status === 'ready');
    const facts = ready.reduce((sum, document) => sum + document.graph_fact_count, 0);
    // The API sends only the newest documents, so the numbers must say what they count.
    const isComplete = list.items.length === list.total;
    const scope = isComplete ? '' : ` among the newest ${list.items.length}`;
    return [
      { label: 'Documents', value: `${list.total}`, note: `${ready.length} ready${scope}` },
      { label: 'Graph facts', value: `${facts}`, note: `From ready documents${scope}` },
    ];
  }

  private getQualityTiles(): readonly Tile[] {
    const quality = this.quality();
    if (!quality) {
      const note = explainMissing(quality);
      return ['Helpful answers', 'Recall@3'].map((label) => ({ label, value: NO_VALUE, note }));
    }
    const ratings = quality.helpful + quality.not_helpful;
    const recall = quality.evaluation?.scores['recall_at_3'];
    return [
      {
        label: 'Helpful answers',
        value: ratings > 0 ? toPercent(quality.helpful / ratings) : NO_VALUE,
        note: ratings > 0 ? `${quality.helpful} of ${ratings} ratings` : 'No ratings yet',
      },
      {
        label: 'Recall@3',
        value: recall === undefined ? NO_VALUE : toPercent(recall),
        note:
          recall === undefined
            ? 'Not measured yet'
            : 'Relevant documents found in the first 3 results',
      },
    ];
  }
}

/** Undefined while loading, null if it failed. The rest of the page works without the data. */
function loadOnce<T>(request: Observable<T>): Signal<T | null | undefined> {
  return toSignal(request.pipe(catchError(() => of(null))));
}

function explainMissing(value: unknown): string {
  return value === undefined ? 'Loading' : 'Could not be loaded';
}

function toPercent(share: number): string {
  return `${Math.round(share * 100)}%`;
}
