import { Component, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
interface Quota {name:string;displayName:string;limit:number;usage:number;available:number;unit:string}
interface Result {subscriptionId:string;region:string;quotas:Quota[]}
interface Report {total:number;warningCount:number;criticalCount:number;averageUtilizationPercent:number}
@Component({selector:'app-root',standalone:true,imports:[CommonModule,FormsModule],templateUrl:'./app.component.html'})
export class AppComponent {
 private http=inject(HttpClient);
 subscription='';region='swedencentral';filter='';quotas:Quota[]=[];selected:Quota|null=null;report:Report|null=null;error='';loading=false;
 get visible(){return this.quotas.filter(q=>(q.name+' '+q.displayName).toLowerCase().includes(this.filter.toLowerCase()));}
 get warnings(){return this.quotas.filter(q=>q.limit>0&&q.usage/q.limit>=0.8).length;}
 percent(q:Quota){return q.limit>0?Math.round(q.usage/q.limit*100):0;}
 load(){if(!this.subscription.trim()||!this.region.trim()){this.error='Enter subscription and region';return;}this.error='';this.loading=true;this.selected=null;this.report=null;this.http.get<Result>('/api/subscriptions/'+encodeURIComponent(this.subscription)+'/regions/'+encodeURIComponent(this.region)+'/quotas').subscribe({next:r=>{this.quotas=r.quotas;this.loading=false;},error:()=>{this.error='Unable to load quotas. Check API and Azure permissions.';this.loading=false;}});}
 details(q:Quota){this.error='';this.http.get<Quota>('/api/subscriptions/'+encodeURIComponent(this.subscription)+'/regions/'+encodeURIComponent(this.region)+'/quotas/'+encodeURIComponent(q.name)).subscribe({next:q=>this.selected=q,error:()=>this.error='Unable to load details'});}
 generate(){
  this.error='';
  this.report=null;
  const quotas=this.visible
    .filter(q=>Number.isFinite(q.limit)&&Number.isFinite(q.usage)&&q.limit>0&&q.usage>=0)
    .map(q=>({name:q.name ?? null,limit:q.limit,usage:q.usage}));
  if(!quotas.length){this.error='No valid quota values available for a report.';return;}
  this.http.post<Report>('/api/reports/preview',{quotas}).subscribe({
    next:result=>{this.report=result;},
    error:(err:HttpErrorResponse)=>{
      const message=err.error?.detail || err.error?.title || err.error?.error;
      const validation=err.error?.errors ? Object.entries(err.error.errors).map(([field,issues])=>field+': '+String(issues)).join('; ') : '';
      this.error='Unable to generate report (HTTP '+err.status+'). '+(validation||message||'Please retry.');
    }
  });
 }
}
