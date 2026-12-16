import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class QueryEngineService {
  private readonly apiUrl = 'http://localhost:8000/api';

  constructor(private http: HttpClient) { }

  get<T>(endpoint: string, params?: HttpParams): Observable<T> {
    return this.http.get<T>(this.url(endpoint), { params, headers: this.authHeaders() });
  }

  getBlob(endpoint: string): Observable<Blob> {
    return this.http.get(this.url(endpoint), {
      headers: this.authHeaders(),
      responseType: 'blob'
    });
  }

  post<T>(endpoint: string, body: unknown): Observable<T> {
    return this.http.post<T>(this.url(endpoint), body, { headers: this.authHeaders() });
  }

  put<T>(endpoint: string, body: unknown): Observable<T> {
    return this.http.put<T>(this.url(endpoint), body, { headers: this.authHeaders() });
  }

  patch<T>(endpoint: string, body: unknown): Observable<T> {
    return this.http.patch<T>(this.url(endpoint), body, { headers: this.authHeaders() });
  }

  delete<T>(endpoint: string, params?: HttpParams): Observable<T> {
    return this.http.delete<T>(this.url(endpoint), { params, headers: this.authHeaders() });
  }

  private authHeaders(): HttpHeaders {
    const token = sessionStorage.getItem('access_token') || sessionStorage.getItem('google_id_token');
    return token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
  }

  private url(endpoint: string): string {
    return `${this.apiUrl}/${endpoint.replace(/^\/+/, '')}`;
  }
}
