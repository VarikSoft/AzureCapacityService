import { Component, ElementRef, ViewChild, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
interface Quota {name:string;displayName:string;limit:number;usage:number;available:number;unit:string}
interface Report {total:number;warningCount:number;criticalCount:number;averageUtilizationPercent:number}
interface Result {subscriptionId:string;region:string;quotas:Quota[]}
@Component({selector:'app-root',standalone:true,imports:[CommonModule,FormsModule],templateUrl:'./app.component.html'})
export class AppComponent {
 private http=inject(HttpClient);
 @ViewChild('reportSection') set reportSection(element:ElementRef<HTMLElement>|undefined){
  if(element && this.report) element.nativeElement.scrollIntoView({behavior:'smooth',block:'start'});
 }
 subscription='';region='swedencentral';filter='';quotas:Quota[]=[];selected:Quota|null=null;error='';loading=false;report:Report|null=null;reportLoading=false;pdfLoading=false;
 get visible(){return this.quotas.filter(q=>(q.name+' '+q.displayName).toLowerCase().includes(this.filter.toLowerCase()));}
 get warnings(){return this.quotas.filter(q=>q.limit>0&&q.usage/q.limit>=0.8).length;}
 percent(q:Quota){return q.limit>0?Math.round(q.usage/q.limit*100):0;}
 load(){if(!this.subscription.trim()||!this.region.trim()){this.error='Enter subscription and region';return;}this.error='';this.loading=true;this.selected=null;this.report=null;this.http.get<Result>('/api/subscriptions/'+encodeURIComponent(this.subscription)+'/regions/'+encodeURIComponent(this.region)+'/quotas').subscribe({next:r=>{this.quotas=r.quotas;this.loading=false;},error:()=>{this.error='Unable to load quotas. Check API and Azure permissions.';this.loading=false;}});}
 details(q:Quota){this.error='';this.http.get<Quota>('/api/subscriptions/'+encodeURIComponent(this.subscription)+'/regions/'+encodeURIComponent(this.region)+'/quotas/'+encodeURIComponent(q.name)).subscribe({next:q=>this.selected=q,error:()=>this.error='Unable to load details'});}
 private reportPayload(){
  return {subscriptionId:this.subscription,region:this.region,quotas:this.visible.map(q=>({
   name:q.name,displayName:q.displayName,limit:Number.isFinite(q.limit)?q.limit:null,
   usage:Number.isFinite(q.usage)?q.usage:null
  }))};
 }
 private reportError(err:HttpErrorResponse){
  const detail=err.error?.detail||err.error?.error||err.error?.title;
  return 'Report failed (HTTP '+err.status+'): '+(detail||'Check Python runtime and API logs.');
 }
 generate(){
  this.error='';this.reportLoading=true;this.report=null;
  this.http.post<Report>('/api/reports/preview',this.reportPayload()).subscribe({
   next:r=>{this.report=r;this.reportLoading=false;},
   error:e=>{this.error=this.reportError(e);this.reportLoading=false;}
  });
 }
 downloadPdf(){
  this.error='';this.pdfLoading=true;
  this.http.post('/api/reports/pdf',this.reportPayload(),{responseType:'blob'}).subscribe({
   next:blob=>{
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');a.href=url;a.download='azure-capacity-report.pdf';a.click();
    URL.revokeObjectURL(url);this.pdfLoading=false;
   },
   error:e=>{this.error=this.reportError(e);this.pdfLoading=false;}
  });
 }
}
