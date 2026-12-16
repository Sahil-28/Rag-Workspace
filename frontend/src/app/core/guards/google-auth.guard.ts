import { CanActivateFn, Router } from '@angular/router';
import { inject } from '@angular/core';

export const googleAuthGuard: CanActivateFn = () => {
  const router = inject(Router);
  return (sessionStorage.getItem('access_token') || sessionStorage.getItem('google_id_token'))
    ? true
    : router.createUrlTree(['/login']);
};
