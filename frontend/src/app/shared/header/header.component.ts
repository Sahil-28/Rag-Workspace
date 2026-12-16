import { CommonModule } from '@angular/common';
import { Component, OnDestroy } from '@angular/core';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { Subscription, filter } from 'rxjs';

@Component({
  selector: 'app-header',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './header.component.html',
  styleUrl: './header.component.css'
})
export class HeaderComponent implements OnDestroy {
  isLoggedIn = this.hasSession();
  displayName = this.getSignedInName();
  userInitials = this.getUserInitials();
  private readonly navigationSubscription: Subscription;

  constructor(private readonly router: Router) {
    this.navigationSubscription = this.router.events
      .pipe(filter((event): event is NavigationEnd => event instanceof NavigationEnd))
      .subscribe(() => {
        this.isLoggedIn = this.hasSession();
        this.displayName = this.getSignedInName();
        this.userInitials = this.getUserInitials();
      });
  }

  logout(): void {
    sessionStorage.removeItem('google_id_token');
    sessionStorage.removeItem('access_token');
    sessionStorage.removeItem('signed_in_user');
    this.isLoggedIn = false;
    this.displayName = '';
    this.userInitials = '';
    this.router.navigateByUrl('/login');
  }

  ngOnDestroy(): void {
    this.navigationSubscription.unsubscribe();
  }

  private hasSession(): boolean {
    return !!(sessionStorage.getItem('access_token') || sessionStorage.getItem('google_id_token'));
  }

  private getSignedInName(): string {
    try {
      const user = JSON.parse(sessionStorage.getItem('signed_in_user') ?? '{}');
      if (user.name) {
        return String(user.name).trim().replace(/\b\w/g, (letter: string) => letter.toUpperCase());
      }
      return user.email || '';
    } catch {
      return '';
    }
  }

  private getUserInitials(): string {
    try {
      const user = JSON.parse(sessionStorage.getItem('signed_in_user') ?? '{}');
      const name = String(user.name || user.email?.split('@')[0] || '').trim();
      const parts = name.split(/[\s._-]+/).filter(Boolean);
      if (!parts.length) return '';
      return parts.length > 1
        ? `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
        : parts[0][0].toUpperCase();
    } catch {
      return '';
    }
  }
}
