import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { environment } from '../../../environments/environment';
import { Dashboard } from './dashboard';

const API = environment.apiBaseUrl;
const DOCUMENT = { id: 'a', file_name: 'report.pdf', status: 'ready', graph_fact_count: 7 };

describe('Dashboard', () => {
  let fixture: ComponentFixture<Dashboard>;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Dashboard);
  });

  function getTiles(): readonly string[] {
    fixture.detectChanges();
    const tiles = (fixture.nativeElement as HTMLElement).querySelectorAll('.tiles .card');
    return Array.from(tiles, (tile) =>
      Array.from(tile.children, (child) => child.textContent).join('|'),
    );
  }

  it('says when the numbers only cover the newest documents', () => {
    const old = { ...DOCUMENT, id: 'b', status: 'superseded' };
    http.expectOne(`${API}/documents`).flush({ items: [DOCUMENT, old], total: 80 });
    http
      .expectOne(`${API}/quality`)
      .flush({ helpful: 3, not_helpful: 1, evaluation: { scores: { recall_at_3: 0.972 } } });

    expect(getTiles()).toEqual([
      'Documents|80|1 ready among the newest 2',
      'Graph facts|7|From ready documents among the newest 2',
      'Helpful answers|75%|3 of 4 ratings',
      'Recall@3|97%|Relevant documents found in the first 3 results',
    ]);
  });

  it('shows no invented numbers when the data is missing', () => {
    http.expectOne(`${API}/documents`).flush(null, { status: 500, statusText: 'Error' });
    http.expectOne(`${API}/quality`).flush({ helpful: 0, not_helpful: 0, evaluation: null });

    expect(getTiles()).toEqual([
      'Documents|–|Could not be loaded',
      'Graph facts|–|Could not be loaded',
      'Helpful answers|–|No ratings yet',
      'Recall@3|–|Not measured yet',
    ]);
  });
});
