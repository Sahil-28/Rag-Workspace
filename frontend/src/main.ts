import { ErrorHandler } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import * as Sentry from '@sentry/angular';
import { provideHttpClient } from '@angular/common/http';
import { provideRouter } from '@angular/router';
import { provideZoneChangeDetection } from '@angular/core';
import { AppComponent } from './app/app.component';
import { routes } from './app/app.routes';
import { environment } from './environments/environment';

if (environment.sentryDsn) {
  Sentry.init({ dsn: environment.sentryDsn, environment: environment.appEnvironment });
}

bootstrapApplication(AppComponent, {
  providers: [
    provideHttpClient(),
    provideRouter(routes),
    provideZoneChangeDetection(),
    { provide: ErrorHandler, useValue: environment.sentryDsn ? Sentry.createErrorHandler() : new ErrorHandler() }
  ]
}).catch(err => {
  if (environment.sentryDsn) Sentry.captureException(err);
  console.error(err);
});
