import { Routes } from '@angular/router';
import { LoginComponent } from './features/login/login.component';
import { WorkspaceComponent } from './features/workspace/workspace.component';
import { googleAuthGuard } from './core/guards/google-auth.guard';
import { DocumentsPageComponent } from './features/documents-page/documents-page.component';
import { RetrievalPipelineComponent } from './features/retrieval-pipeline/retrieval-pipeline.component';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'workspace' },
  { path: 'login', component: LoginComponent, title: 'Sign in | RAG Workspace' },
  {
    path: 'workspace', canActivate: [googleAuthGuard], component: WorkspaceComponent,
    title: 'Your Workspaces | RAG Workspace'
  },
  {
    path: 'upload', canActivate: [googleAuthGuard], component: DocumentsPageComponent,
    title: 'Upload Documents | RAG App'
  },
  {
    path: 'documents/:storedName/retrieval', canActivate: [googleAuthGuard], component: RetrievalPipelineComponent,
    title: 'Document Retrieval | RAG App'
  },
  {
    path: 'workspaces/:workspaceId/retrieval', canActivate: [googleAuthGuard], component: RetrievalPipelineComponent,
    title: 'Workspace Retrieval | RAG App'
  },
  { path: '**', redirectTo: 'workspace' }
];
