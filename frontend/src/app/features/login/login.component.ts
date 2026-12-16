import { CommonModule } from '@angular/common';
import { AfterViewInit, Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { QueryEngineService } from '../../core/services/query-engine.service';
import { environment } from '../../../environments/environment';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './login.component.html',
  styleUrl: './login.component.css'
})
export class LoginComponent implements AfterViewInit {
  isSignUp = false;
  email = '';
  password = '';
  message = '';
  constructor(private api: QueryEngineService, private router: Router) { }

  ngAfterViewInit(): void {
    this.initializeGoogleSignIn();
  }

  private initializeGoogleSignIn(): void {
    const google = (window as any).google;
    if (!google?.accounts?.id) {
      window.setTimeout(() => this.initializeGoogleSignIn(), 200);
      return;
    }
    if (!environment.googleClientId || environment.googleClientId.includes('YOUR_')) {
      this.message = 'Configure the Google OAuth client ID in frontend/src/environments/environment.ts.';
      return;
    }

    google.accounts.id.initialize({
      client_id: environment.googleClientId,
      callback: (response: { credential: string }) => this.completeGoogleSignIn(response.credential)
    });
    google.accounts.id.renderButton(document.getElementById('google-signin-button'), {
      type: 'standard',
      theme: 'outline',
      size: 'large',
      text: 'continue_with',
      shape: 'rectangular',
      width: 360
    });
  }

  private completeGoogleSignIn(credential: string): void {
    this.message = '';
    this.api.post<{ sub: string; email: string; name?: string }>('auth/google', { credential }).subscribe({
      next: user => {
        sessionStorage.setItem('google_id_token', credential);
        sessionStorage.setItem('signed_in_user', JSON.stringify(user));
        this.router.navigateByUrl('/workspace');
      },
      error: error => {
        this.message = error.error?.detail ?? 'Google sign-in failed. Please try again.';
      }
    });
  }

  toggleMode(): void {
    this.isSignUp = !this.isSignUp;
    this.message = '';
  }

  submit(): void {
    this.message = '';
    const endpoint = this.isSignUp ? 'auth/register' : 'auth/login';
    this.api.post<{ access_token: string; user: { id: number; email: string } }>(endpoint, {
      email: this.email,
      password: this.password
    }).subscribe({
      next: response => {
        sessionStorage.setItem('access_token', response.access_token);
        sessionStorage.setItem('signed_in_user', JSON.stringify(response.user));
        this.router.navigateByUrl('/workspace');
      },
      error: error => {
        this.message = error.error?.detail ?? 'Authentication failed. Please try again.';
      }
    });
  }

}
