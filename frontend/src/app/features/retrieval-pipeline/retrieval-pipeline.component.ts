import { CommonModule } from '@angular/common';
import { Component, DestroyRef, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { QueryEngineService } from '../../core/services/query-engine.service';
import { catchError, forkJoin, map, of } from 'rxjs';

interface ChatSource {
  rank: number;
  source: string;
  chunk_index: number | null;
  page: number | null;
  relevance: number;
  text: string;
  images?: string[];
  pageImageUrl?: string;
}

interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
  sources?: ChatSource[];
}

interface ChatResponse {
  answer: string;
  sources: ChatSource[];
}

@Component({
  selector: 'app-retrieval-pipeline',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './retrieval-pipeline.component.html',
  styleUrl: './retrieval-pipeline.component.css'
})
export class RetrievalPipelineComponent {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private destroyRef = inject(DestroyRef);
  private queryEngine = inject(QueryEngineService);

  readonly workspaceId = this.route.snapshot.paramMap.get('workspaceId');
  readonly storedName = this.route.snapshot.paramMap.get('storedName') ?? '';
  readonly documentName = this.workspaceId
    ? this.activeWorkspaceName()
    : (this.storedName.split('_').slice(1).join('_') || this.storedName);
  readonly question = signal('');
  readonly messages = signal<ChatTurn[]>([]);
  readonly pending = signal(false);
  readonly error = signal('');
  readonly selectedSource = signal<ChatSource | null>(null);
  private objectUrls: string[] = [];
  readonly sourceTab = signal<'chunks' | 'document'>('chunks');

  constructor() {
    this.destroyRef.onDestroy(() => {
      for (const url of this.objectUrls) URL.revokeObjectURL(url);
    });
  }

  backToDocuments(): void {
    this.router.navigate(['/upload']);
  }

  private activeWorkspaceName(): string {
    try {
      return JSON.parse(sessionStorage.getItem('active_workspace') ?? '{}').name ?? 'Workspace';
    } catch {
      return 'Workspace';
    }
  }

  selectSource(source: ChatSource): void {
    this.selectedSource.set(source);
    this.sourceTab.set('chunks');
  }

  showSourceTab(tab: 'chunks' | 'document'): void {
    this.sourceTab.set(tab);
  }

  hasImages(sources?: ChatSource[]): boolean {
    return !!sources?.some(source => !!source.images?.length);
  }

  sourcePageUrlFor(source: ChatSource): string | null {
    if (!source.page || !source.source.toLowerCase().endsWith('.pdf')) return null;
    return source.pageImageUrl ?? null;
  }

  sourcePageUrl(): string | null {
    const source = this.selectedSource();
    return source ? this.sourcePageUrlFor(source) : null;
  }

  onEnter(event: Event): void {
    const keyboardEvent = event as KeyboardEvent;
    if (keyboardEvent.shiftKey) return;
    event.preventDefault();
    this.ask(event);
  }

  ask(event: Event): void {
    event.preventDefault();
    const question = this.question().trim();
    if (!question || this.pending()) return;

    const history = this.messages().map(({ role, content }) => ({ role, content }));
    this.messages.update(messages => [...messages, { role: 'user', content: question }]);
    this.question.set('');
    this.pending.set(true);
    this.error.set('');

    const endpoint = this.workspaceId
      ? `/workspaces/${encodeURIComponent(this.workspaceId)}/retrieval`
      : `/documents/${encodeURIComponent(this.storedName)}/retrieval`;
    this.queryEngine.post<ChatResponse>(endpoint, { question, history }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: response => {
        this.loadSourceAssets(response.sources).pipe(takeUntilDestroyed(this.destroyRef)).subscribe(sources => {
          this.messages.update(messages => [...messages, {
            role: 'assistant', content: response.answer, sources
          }]);
          if (sources.length) this.selectSource(sources[0]);
          this.pending.set(false);
        });
      },
      error: err => {
        this.error.set(err.error?.detail ?? 'Could not get an answer. Please try again.');
        this.pending.set(false);
      }
    });
  }

  private loadSourceAssets(sources: ChatSource[]) {
    if (!sources.length) return of([] as ChatSource[]);
    return forkJoin(sources.map(source => {
      const imageRequests = (source.images ?? []).map(url => this.queryEngine.getBlob(url).pipe(
        map(blob => URL.createObjectURL(blob)),
        catchError(() => of(''))
      ));
      const pageRequest = source.page && source.source.toLowerCase().endsWith('.pdf')
        ? this.queryEngine.getBlob(`/documents/${encodeURIComponent(source.source)}/pages/${source.page}`).pipe(
            map(blob => URL.createObjectURL(blob)),
            catchError(() => of(null))
          )
        : of(null);
      return forkJoin({
        images: imageRequests.length ? forkJoin(imageRequests) : of([] as string[]),
        pageImageUrl: pageRequest
      }).pipe(map(assets => {
        const loadedImages = assets.images.filter(Boolean);
        this.objectUrls.push(...loadedImages);
        if (assets.pageImageUrl) this.objectUrls.push(assets.pageImageUrl);
        return { ...source, images: loadedImages, pageImageUrl: assets.pageImageUrl ?? undefined };
      }));
    }));
  }
}
