import { Component, ElementRef, ViewChild, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { DomSanitizer, SafeUrl } from '@angular/platform-browser';

interface Quota {
  name: string;
  displayName: string;
  limit: number;
  usage: number;
  available: number;
  unit: string;
}

interface Report {
  total: number;
  warningCount: number;
  criticalCount: number;
  averageUtilizationPercent: number;
  chartSvgBase64?: string;
  riskSvgBase64?: string;
}

interface Result {
  subscriptionId: string;
  region: string;
  quotas: Quota[];
}

interface ReportContext {
  subscription: string;
  region: string;
  isDemo: boolean;
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.component.html'
})
export class AppComponent {
  private readonly http = inject(HttpClient);
  private readonly sanitizer = inject(DomSanitizer);
  utilizationChartUrl: SafeUrl | null = null;
  riskChartUrl: SafeUrl | null = null;
  private loadRequestId = 0;
  private reportRequestId = 0;

  @ViewChild('reportSection') set reportSection(element: ElementRef<HTMLElement> | undefined) {
    // The section is created after the Python preview request succeeds.
    if (element && (this.report || this.reportLoading)) {
      requestAnimationFrame(() => {
        element.nativeElement.focus({ preventScroll: true });
        element.nativeElement.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }

  subscription = '';
  region = 'swedencentral';
  filter = '';
  quotas: Quota[] = [];
  isDemo = false;
  error = '';
  loading = false;
  report: Report | null = null;
  reportLoading = false;
  pdfLoading = false;
  reportQuotas: Quota[] = [];
  reportContext: ReportContext = { subscription: '', region: '', isDemo: false };

  get visible(): Quota[] {
    const term = this.filter.trim().toLowerCase();
    return this.quotas.filter(q => (q.name + ' ' + q.displayName).toLowerCase().includes(term));
  }

  get warnings(): number {
    return this.quotas.filter(q => q.limit > 0 && q.usage / q.limit >= 0.8).length;
  }

  get critical(): number {
    return this.quotas.filter(q => q.limit > 0 && q.usage / q.limit >= 0.95).length;
  }

  private trustedSvg(encoded?: string): SafeUrl | null {
    if (!encoded || encoded.length > 200000 || !/^[A-Za-z0-9+/]+={0,2}$/.test(encoded))
      return null;
    // The SVG is generated and XML-escaped by our own server-side Python script.
    return this.sanitizer.bypassSecurityTrustUrl('data:image/svg+xml;base64,' + encoded);
  }

  percent(q: Quota): number {
    return q.limit > 0 ? Math.round(q.usage / q.limit * 100) : 0;
  }

  barWidth(q: Quota): number {
    return Math.max(0, Math.min(100, this.percent(q)));
  }

  private clearReport(): void {
    this.reportRequestId++;
    this.report = null;
    this.reportQuotas = [];
    this.utilizationChartUrl = null;
    this.riskChartUrl = null;
    this.reportLoading = false;
  }

  load(): void {
    if (!this.subscription.trim() || !this.region.trim()) {
      this.error = 'Enter subscription and region.';
      return;
    }
    const requestId = ++this.loadRequestId;
    this.clearReport();
    this.error = '';
    this.loading = true;
    this.isDemo = false;
    this.quotas = [];
    this.filter = '';

    this.http.get<Result>('/api/subscriptions/' + encodeURIComponent(this.subscription) +
      '/regions/' + encodeURIComponent(this.region) + '/quotas').subscribe({
      next: result => {
        if (requestId !== this.loadRequestId) return;
        this.quotas = result.quotas ?? [];
        this.loading = false;
      },
      error: () => {
        if (requestId !== this.loadRequestId) return;
        this.error = 'Unable to load quotas. Check API and Azure permissions.';
        this.loading = false;
      }
    });
  }

  loadDemo(): void {
    // Demo data is entirely separate from Azure responses; it is never presented as live.
    this.loadRequestId++;
    this.clearReport();
    this.loading = false;
    this.error = '';
    this.selected = null;
    this.filter = '';
    this.isDemo = true;
    // Preserve the real subscription entered in the form for switching back.

    const examples: Array<[string, string, number, number]> = [
      ['cores', 'Total Regional vCPUs', 200, 196],
      ['standardDSv5Family', 'Standard DSv5 Family vCPUs', 80, 74],
      ['lowPriorityCores', 'Total Regional Spot vCPUs', 100, 88],
      ['standardESv5Family', 'Standard ESv5 Family vCPUs', 96, 79],
      ['standardFSv2Family', 'Standard FSv2 Family vCPUs', 100, 73],
      ['standardDASv5Family', 'Standard DASv5 Family vCPUs', 80, 48],
      ['standardBSFamily', 'Standard BS Family vCPUs', 50, 23],
      ['standardLSv3Family', 'Standard LSv3 Family vCPUs', 64, 21],
      ['standardNCFamily', 'Standard NC Family vCPUs', 24, 4],
      ['standardNVFamily', 'Standard NV Family vCPUs', 20, 1],
      ['standardHBFamily', 'Standard HB Family vCPUs', 32, 0]
    ];
    this.quotas = examples.map(([name, displayName, limit, usage]) => ({
      name, displayName, limit, usage, available: limit - usage, unit: 'Count'
    }));
  }

  private reportPayload(quotas: Quota[], context: ReportContext) {
    return {
      subscriptionId: context.subscription,
      region: context.region,
      isDemo: context.isDemo,
      quotas: quotas.map(q => ({
        name: q.name,
        displayName: q.displayName,
        limit: Number.isFinite(q.limit) ? q.limit : null,
        usage: Number.isFinite(q.usage) ? q.usage : null
      }))
    };
  }

  private reportError(err: HttpErrorResponse): string {
    const detail = err.error?.detail || err.error?.error || err.error?.title;
    return 'Report failed (HTTP ' + err.status + '): ' +
      (detail || 'Check Python runtime and API logs.');
  }

  generate(): void {
    const rows = this.visible.map(q => ({ ...q }));
    if (!rows.length || this.reportLoading) return;

    const context: ReportContext = {
      subscription: this.isDemo ? 'DEMO-SUBSCRIPTION' : this.subscription,
      region: this.region,
      isDemo: this.isDemo
    };
    const requestId = ++this.reportRequestId;
    this.error = '';
    this.reportLoading = true;
    this.report = null;
    this.reportQuotas = [];
    this.utilizationChartUrl = null;
    this.riskChartUrl = null;
    requestAnimationFrame(() => this.jumpToReport());

    // The preview summary is generated by the Python script on the API server.
    this.http.post<Report>('/api/reports/preview', this.reportPayload(rows, context)).subscribe({
      next: result => {
        if (requestId !== this.reportRequestId) return;
        this.reportQuotas = rows;
        this.reportContext = context;
        this.utilizationChartUrl = this.trustedSvg(result.chartSvgBase64);
        this.riskChartUrl = this.trustedSvg(result.riskSvgBase64);
        this.report = result;
        this.reportLoading = false;
      },
      error: err => {
        if (requestId !== this.reportRequestId) return;
        this.error = this.reportError(err);
        this.reportLoading = false;
        requestAnimationFrame(() =>
          document.getElementById('dashboard-error')?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
      }
    });
  }

  jumpToReport(): void {
    document.getElementById('capacity-report')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  downloadPdf(): void {
    if (this.pdfLoading) return;
    this.error = '';
    this.pdfLoading = true;
    // Keep the PDF consistent with the currently displayed preview even after filtering.
    const rows = this.report ? this.reportQuotas : this.visible;
    const context = this.report ? this.reportContext : {
      subscription: this.isDemo ? 'DEMO-SUBSCRIPTION' : this.subscription,
      region: this.region,
      isDemo: this.isDemo
    };

    this.http.post('/api/reports/pdf', this.reportPayload(rows, context), { responseType: 'blob' }).subscribe({
      next: blob => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = context.isDemo ? 'azure-capacity-DEMO-report.pdf' : 'azure-capacity-report.pdf';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        this.pdfLoading = false;
      },
      error: err => {
        this.error = this.reportError(err);
        this.pdfLoading = false;
        requestAnimationFrame(() =>
          document.getElementById('dashboard-error')?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
      }
    });
  }
}
