// Orthographic diagnostic preview, not a native HOI4 shader.
#include <algorithm>
#include <array>
#include <cmath>
using namespace std;
using V=array<double,3>;
using C=array<double,4>;
inline double dot(V a,V b){return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];}
inline V scale(V a,double f){for(auto &v:a)v*=f;return a;}
inline V add(V a,V b){for(int j=0;j<3;j++)a[j]+=b[j];return a;}
inline V unit(V a){return scale(a,1/sqrt(max(1e-40,dot(a,a))));}
inline V cross(V a,V b){return {a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};}
struct Level {int w,h;unsigned char *pixels;};
struct Tex {int count; Level levels[16];};
inline C sample(const Level& l,double u,double v){
 double x=u*l.w-.5,y=v*l.h-.5;
 int i=floor(x),j=floor(y);
 double fx=x-i,fy=y-j;
 i=(i%l.w+l.w)%l.w;j=(j%l.h+l.h)%l.h;
 auto a=l.pixels+4*(j*l.w+i), b=l.pixels+4*(j*l.w+(i+1)%l.w);
 auto c=l.pixels+4*(((j+1)%l.h)*l.w+i), d=l.pixels+4*(((j+1)%l.h)*l.w+(i+1)%l.w);
 C r;for(int k=0;k<4;k++)r[k]=(a[k]+fx*(b[k]-a[k]))*(1-fy)+(c[k]+fx*(d[k]-c[k]))*fy;
 return r;
}
inline C tri(const Tex& t,double u,double v,double lod){
 lod=clamp(lod,0.,double(t.count-1));int i=floor(lod);double f=lod-i;
 C a=sample(t.levels[i],u,v);if(f==0)return a;
 C b=sample(t.levels[i+1],u,v);
 for(int k=0;k<4;k++)a[k]+=f*(b[k]-a[k]);return a;
}
extern "C" void render(int size,int count,const double *points,const int *owners,const Tex *maps,int cull,double bias,double *out){
 for(int face=0;face<count;face++){
  const double *a=points+face*36,*b=a+12,*c=b+12;
  double x1=b[0]-a[0],x2=c[0]-a[0],y1=b[1]-a[1],y2=c[1]-a[1],area=x1*y2-y1*x2;
  if(abs(area)<1e-12||(cull&&area>=0))continue;
  int left=max(0,(int)ceil(min({a[0],b[0],c[0]})-.5)),right=min(size-1,(int)floor(max({a[0],b[0],c[0]})-.5));
  int top=max(0,(int)ceil(min({a[1],b[1],c[1]})-.5)),bottom=min(size-1,(int)floor(max({a[1],b[1],c[1]})-.5));
  const Tex* tex=maps+3*owners[face];
  double lod[3]={};
  for(int k=0;k<3;k++)if(tex[k].count){
   double w=tex[k].levels[0].w,h=tex[k].levels[0].h;
   double du1=(b[10]-a[10])*w,du2=(c[10]-a[10])*w,dv1=(b[11]-a[11])*h,dv2=(c[11]-a[11])*h;
   double r=max(hypot(du1*y2-du2*y1,dv1*y2-dv2*y1),hypot(du2*x1-du1*x2,dv2*x1-dv1*x2))/abs(area);
   lod[k]=log2(max(r,1e-12))+bias;
  }
  for(int y=top;y<=bottom;y++)for(int x=left;x<=right;x++){
   double dx=x+.5-a[0],dy=y+.5-a[1],u=(dx*y2-dy*x2)/area,v=(dy*x1-dx*y1)/area;
   if(u< -1e-10||v< -1e-10||u+v>1+1e-10)continue;
   auto val=[&](int k){return a[k]+u*(b[k]-a[k])+v*(c[k]-a[k]);};
   double *p=out+26*(size*y+x),z=val(2);
   if(p[0]&&z<=p[2])continue;
   p[0]=face+1;p[1]=owners[face];p[2]=z;
   p[3]=val(10);p[4]=val(11);
   V n=unit({val(3),val(4),val(5)}),t={val(6),val(7),val(8)};
   t=unit(add(t,scale(n,-dot(t,n))));
   V bin=scale(cross(n,t),val(9)>=0?1:-1);
   C d=tri(tex[0],p[3],p[4],lod[0]),r=tri(tex[1],p[3],p[4],lod[1]),s=tex[2].count?tri(tex[2],p[3],p[4],lod[2]):C{};
   for(int k=0;k<4;k++){p[14+k]=d[k];p[18+k]=r[k];p[22+k]=s[k];}
   double nx=r[0]/127.5-1,ny=r[3]/127.5-1;
   V mapped=unit(add(add(scale(t,nx),scale(bin,ny)),scale(n,sqrt(max(0.,1.-nx*nx-ny*ny)))));
   V lights[2]={unit({-.48,.85,-.6}),unit({.7,.38,.4})};
   for(int k=0;k<3;k++){
    p[5+k]=mapped[k];
    for(int j=0;j<2;j++)p[8+j*3+k]=d[k]*(.44+.56*max(0.,dot(mapped,lights[j])));
   }
  }
 }
}
