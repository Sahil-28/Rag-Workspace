import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { QueryEngineService } from '../../core/services/query-engine.service';

interface Workspace { id: number; name: string; description: string; createdAt: string; }

@Component({
  selector: 'app-workspace',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './workspace.component.html',
  styleUrl: './workspace.component.css'
})
export class WorkspaceComponent implements OnInit {
  workspaces: Workspace[] = [];
  name = '';
  description = '';
  showForm = false;
  loading = true;
  saving = false;
  message = '';

  constructor(private router: Router, private api: QueryEngineService) { }

  ngOnInit(): void { this.loadWorkspaces(); }

  loadWorkspaces(): void {
    this.loading = true;
    this.api.get<Workspace[]>('workspaces').subscribe({
      next: items => { this.workspaces = items; this.loading = false; },
      error: error => {
        this.loading = false;
        this.message = error.error?.detail ?? 'Could not load your workspaces. Please try again.';
      }
    });
  }

  createWorkspace(): void {
    const name = this.name.trim();
    if (!name || this.saving) return;
    this.saving = true;
    this.message = '';
    this.api.post<Workspace>('workspaces', { name, description: this.description.trim() }).subscribe({
      next: workspace => {
        this.workspaces = [workspace, ...this.workspaces];
        this.name = '';
        this.description = '';
        this.showForm = false;
        this.saving = false;
      },
      error: error => {
        this.saving = false;
        this.message = error.error?.detail ?? 'Could not create workspace. Please try again.';
      }
    });
  }

  openWorkspace(workspace: Workspace): void {
    sessionStorage.setItem('active_workspace', JSON.stringify(workspace));
    this.router.navigateByUrl('/upload');
  }

  deleteWorkspace(id: number, event: Event): void {
    event.stopPropagation();
    this.api.delete<void>(`workspaces/${id}`).subscribe({
      next: () => { this.workspaces = this.workspaces.filter(workspace => workspace.id !== id); },
      error: error => { this.message = error.error?.detail ?? 'Could not delete workspace. Please try again.'; }
    });
  }
}
