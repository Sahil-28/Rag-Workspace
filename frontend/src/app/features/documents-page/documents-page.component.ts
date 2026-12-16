import { Component, computed, DestroyRef, ElementRef, inject, signal, ViewChild } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { CommonModule } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { timer, exhaustMap, tap, takeWhile, forkJoin, of } from 'rxjs';
import { catchError, map } from 'rxjs/operators';
import { QueryEngineService } from '../../core/services/query-engine.service';
import { ConfirmDialogComponent } from '../../shared/confirm-dialog/confirm-dialog.component';

interface UploadDocumentsResponse {
  uploaded: string[];
  count: number;
  job_id: string;
}

interface StoredDocument {
  stored_name: string;
  name: string;
  size: number;
  uploaded_at: number;
}

interface IndexingStatusResponse {
  status: 'queued' | 'processing' | 'completed' | 'failed';
  stage?: string;
  progress?: number;
  error?: string;
}

interface IngestionElement {
  type: string;
  source: string;
  page?: number | null;
  text?: string;
  image_url?: string;
}

interface IngestionChunk {
  index: number;
  source: string;
  page?: number | null;
  text: string;
  summary: string;
}

interface IngestionDetails {
  total_elements: number;
  counts: Record<string, number>;
  elements: IngestionElement[];
  chunks: IngestionChunk[];
}

type JobStatus = 'uploading' | 'queued' | 'processing' | 'completed' | 'failed';
type StepState = 'done' | 'active' | 'pending' | 'failed';

interface IngestionJob {
  localId: string;
  jobId?: string;
  files: string[];
  status: JobStatus;
  stage?: string;
  progress?: number;
  failedStage?: JobStatus; // the stage the job was in when it failed
  startedAt: Date;
  finishedAt?: Date;
  error?: string;
}

@Component({
  selector: 'app-documents-page',
  standalone: true,
  imports: [
    CommonModule,
    ConfirmDialogComponent
  ],
  templateUrl: './documents-page.component.html',
  styleUrl: './documents-page.component.css'
})
export class DocumentsPageComponent {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private destroyRef = inject(DestroyRef);
  private queryEngine = inject(QueryEngineService);

  @ViewChild('fileInput') private fileInput?: ElementRef<HTMLInputElement>;

  workspaceName = this.getActiveWorkspace()?.name ?? 'Workspace';
  workspaceId = String(this.getActiveWorkspace()?.id ?? '');

  readonly steps: { key: JobStatus; label: string }[] = [
    { key: 'uploading', label: 'Uploading' },
    { key: 'queued', label: 'Queued' },
    { key: 'processing', label: 'Processing' },
    { key: 'completed', label: 'Completed' }
  ];

  jobs = signal<IngestionJob[]>([]);
  notice = signal<string>('');
  activeTab = signal<'activity' | 'details' | 'documents'>('documents');
  selectedJobId = signal<string | null>(null);
  ingestionDetails = signal<IngestionDetails | null>(null);
  selectedElement = signal<IngestionElement | null>(null);
  storedDocuments = signal<StoredDocument[]>([]);
  documentPendingDeletion = signal<StoredDocument | null>(null);
  private objectUrls: string[] = [];

  elementFilter = signal<string>('all');

  filteredElements = computed(() => {
    const details = this.ingestionDetails();
    if (!details) return [];
    const filter = this.elementFilter();
    return filter === 'all' ? details.elements : details.elements.filter(e => e.type === filter);
  });

  @ViewChild('chunksPanel') private chunksPanel?: ElementRef<HTMLElement>;

  setElementFilter(type: string): void {
    this.elementFilter.set(type);
    const current = this.selectedElement();
    if (current && type !== 'all' && current.type !== type) this.selectedElement.set(null);
  }

  scrollToChunks(): void {
    this.chunksPanel?.nativeElement.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // Documents indexed during this session. Replace with a server count once you have a list endpoint.
  documentCount = computed(() => this.storedDocuments().length);
  activeCount = computed(() =>
    this.jobs().filter(j => j.status !== 'completed' && j.status !== 'failed').length
  );
  hasCompletedJobs = computed(() => this.jobs().some(job => job.status === 'completed' && !!job.jobId));

  constructor() {
    this.destroyRef.onDestroy(() => this.revokeObjectUrls());
    this.refreshDocuments();
  }

  refreshDocuments(): void {
    if (!this.workspaceId) {
      this.storedDocuments.set([]);
      this.notice.set('Open a workspace before managing its documents.');
      return;
    }
    this.queryEngine.get<{ documents: StoredDocument[] }>(`/workspaces/${encodeURIComponent(this.workspaceId)}/documents`)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: response => this.storedDocuments.set(response.documents),
        error: () => this.notice.set('Could not load saved documents.')
      });
  }

  downloadDocument(document: StoredDocument): void {
    this.queryEngine.getBlob(`/documents/file/${encodeURIComponent(document.stored_name)}`)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: blob => {
          const url = URL.createObjectURL(blob);
          const anchor = window.document.createElement('a');
          anchor.href = url;
          anchor.download = document.name;
          anchor.click();
          setTimeout(() => URL.revokeObjectURL(url), 60_000);
        },
        error: () => this.notice.set('Could not download this document.')
      });
  }

  private revokeObjectUrls(): void {
    for (const url of this.objectUrls) URL.revokeObjectURL(url);
    this.objectUrls = [];
  }

  openRetrievalPipeline(storedName: string): void {
    this.router.navigate(['/documents', storedName, 'retrieval']);
  }

  deleteDocument(document: StoredDocument): void {
    this.documentPendingDeletion.set(document);
  }

  cancelDelete(): void {
    this.documentPendingDeletion.set(null);
  }

  confirmDelete(): void {
    const document = this.documentPendingDeletion();
    if (!document) return;
    this.queryEngine.delete<void>(`/documents/${encodeURIComponent(document.stored_name)}`)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.storedDocuments.update(items => items.filter(item => item.stored_name !== document.stored_name));
          this.documentPendingDeletion.set(null);
          this.notice.set(`Deleted ${document.name}.`);
        },
        error: err => {
          this.documentPendingDeletion.set(null);
          this.notice.set(err.error?.detail ?? 'Could not delete the document.');
        }
      });
  }

  formatFileSize(size: number): string {
    return size < 1024 * 1024 ? `${Math.max(1, Math.round(size / 1024))} KB` : `${(size / (1024 * 1024)).toFixed(1)} MB`;
  }

  backToWorkspaces(): void {
    this.router.navigate(['/workspace']);
  }

  openPicker(): void {
    this.fileInput?.nativeElement.click();
  }

  openWorkspaceRetrieval(): void {
    if (this.workspaceId) this.router.navigate(['/workspaces', this.workspaceId, 'retrieval']);
  }

  private getActiveWorkspace(): { id: number; name: string } | null {
    try {
      return JSON.parse(sessionStorage.getItem('active_workspace') ?? 'null');
    } catch {
      return null;
    }
  }

  onFilesSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const incoming = Array.from(input.files ?? []);
    input.value = ''; // allows picking the same file again

    if (!this.workspaceId) {
      this.notice.set('Open a workspace before uploading documents.');
      return;
    }
    const valid = incoming.filter(f => ['txt', 'md', 'pdf'].includes(f.name.split('.').pop()?.toLowerCase() ?? '')); 
    const skipped = incoming.length - valid.length;
    this.notice.set(skipped > 0 ? `${skipped} file(s) skipped. Only .txt, .md, and .pdf files are supported.` : '');

    if (valid.length) this.startJob(valid);
  }

  private startJob(files: File[]): void {
    this.activeTab.set('activity');
    this.ingestionDetails.set(null);
    this.selectedJobId.set(null);
    const localId = crypto.randomUUID();
    this.jobs.update(list => [
      { localId, files: files.map(f => f.name), status: 'uploading', startedAt: new Date() },
      ...list
    ]);

    const formData = new FormData();
    formData.append('workspace_id', this.workspaceId);
    files.forEach(f => formData.append('files', f));

    this.queryEngine
      .post<UploadDocumentsResponse>('/documents/upload', formData)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: res => {
          this.refreshDocuments();
          this.selectedJobId.set(res.job_id);
          this.patch(localId, {
            jobId: res.job_id,
            status: 'queued',
            files: res.uploaded?.length ? res.uploaded : files.map(f => f.name)
          });
          this.pollStatus(localId, res.job_id);
        },
        error: err => this.fail(localId, err.error?.detail ?? err.message ?? 'Upload failed.')
      });
  }

  openIngestionDetails(): void {
    const selectedId = this.selectedJobId();
    const selectedJob = this.jobs().find(job => job.jobId === selectedId && job.status === 'completed');
    const completedJob = selectedJob ?? this.jobs().find(job => job.status === 'completed' && !!job.jobId);
    if (completedJob?.jobId) this.showDetails(completedJob.jobId);
  }

  showDetails(jobId: string): void {
    this.elementFilter.set('all');
    this.selectedJobId.set(jobId);
    this.activeTab.set('details');
    this.revokeObjectUrls();
    this.ingestionDetails.set(null);
    this.selectedElement.set(null);
    this.queryEngine.get<IngestionDetails>(`/documents/indexing/${encodeURIComponent(jobId)}/details`)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: details => {
          const imageElements = details.elements.filter(element => !!element.image_url);
          if (!imageElements.length) {
            this.ingestionDetails.set(details);
            return;
          }
          forkJoin(imageElements.map(element => this.queryEngine.getBlob(element.image_url!).pipe(
            map(blob => ({ element, url: URL.createObjectURL(blob) })),
            catchError(() => of(null))
          ))).pipe(takeUntilDestroyed(this.destroyRef)).subscribe(results => {
            for (const result of results) {
              if (!result) continue;
              result.element.image_url = result.url;
              this.objectUrls.push(result.url);
            }
            this.ingestionDetails.set(details);
          });
        },
        error: err => this.notice.set(err.error?.detail ?? 'Could not load ingestion details.')
      });
  }

  selectElement(element: IngestionElement): void {
    this.selectedElement.set(element);
  }

  elementLabel(type: string): string {
    return type.replaceAll('_', ' ');
  }

  private pollStatus(localId: string, jobId: string): void {
    timer(1000, 1000)
      .pipe(
        exhaustMap(() =>
          this.queryEngine.get<IndexingStatusResponse>(`/documents/indexing/${encodeURIComponent(jobId)}`)
        ),
        tap(s => {
          if (s.status === 'failed') this.fail(localId, s.error ?? 'Indexing failed.');
          else if (s.status === 'completed') {
            this.patch(localId, { status: 'completed', finishedAt: new Date() });
          } else this.patch(localId, { status: s.status, stage: s.stage, progress: s.progress });
        }),
        takeWhile(s => s.status !== 'completed' && s.status !== 'failed', true),
        takeUntilDestroyed(this.destroyRef)
      )
      .subscribe({
        error: err => this.fail(localId, err.error?.detail ?? err.message ?? 'Lost connection while checking status.')
      });
  }

  private patch(localId: string, changes: Partial<IngestionJob>): void {
    this.jobs.update(list => list.map(j => (j.localId === localId ? { ...j, ...changes } : j)));
  }

  private fail(localId: string, error: string): void {
    this.jobs.update(list =>
      list.map(j =>
        j.localId === localId
          ? { ...j, status: 'failed', failedStage: j.status, error, finishedAt: new Date() }
          : j
      )
    );
  }

  // ---- template helpers ----

  trackJob = (_: number, job: IngestionJob) => job.localId;

  stepState(job: IngestionJob, step: JobStatus): StepState {
    const order = (s: JobStatus) => this.steps.findIndex(x => x.key === s);
    const current = order(job.status === 'failed' ? job.failedStage ?? 'uploading' : job.status);
    const idx = order(step);
    if (idx < current) return 'done';
    if (idx > current) return 'pending';
    if (job.status === 'failed') return 'failed';
    return job.status === 'completed' ? 'done' : 'active';
  }

  isRunning(job: IngestionJob): boolean {
    return job.status !== 'completed' && job.status !== 'failed';
  }

  statusLabel(job: IngestionJob): string {
    switch (job.status) {
      case 'uploading': return 'Uploading files';
      case 'queued': return 'Waiting for indexing to start';
      case 'processing': return 'Indexing in progress';
      case 'completed': return 'Indexed';
      case 'failed': return 'Failed';
    }
  }

  duration(job: IngestionJob): string {
    if (!job.finishedAt) return '';
    const secs = Math.max(1, Math.round((job.finishedAt.getTime() - job.startedAt.getTime()) / 1000));
    return secs < 60 ? `${secs}s` : `${Math.floor(secs / 60)}m ${secs % 60}s`;
  }
}
