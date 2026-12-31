#include <cmath>
#include <algorithm>
#include <cstdint>
using namespace std;
extern "C" void raster(double *v,int *idx,int n,int w,int cull,double *depth,int *id,double *bary){
 for(int i=0;i<n;i++){
  double *a=v+3*idx[i*3],*b=v+3*idx[i*3+1],*c=v+3*idx[i*3+2];
  double ux=b[0]-a[0],uy=b[1]-a[1],vx=c[0]-a[0],vy=c[1]-a[1],det=ux*vy-uy*vx;
  if(abs(det)<1e-10 || (cull&&det>0))continue;
  int x0=max(0,(int)floor(min({a[0],b[0],c[0]}))),x1=min(w-1,(int)ceil(max({a[0],b[0],c[0]})));
  int y0=max(0,(int)floor(min({a[1],b[1],c[1]}))),y1=min(w-1,(int)ceil(max({a[1],b[1],c[1]})));
  for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
   double dx=x+.5-a[0],dy=y+.5-a[1],f=(dx*vy-dy*vx)/det,g=(ux*dy-uy*dx)/det,h=1-f-g;
   if(f<0||g<0||h<0)continue;
   double z=a[2]*h+b[2]*f+c[2]*g;
   int k=y*w+x;
   if(z>depth[k]){
    depth[k]=z; id[k]=i;bary[3*k]=h;bary[3*k+1]=f;bary[3*k+2]=g;
   }
  }
 }
}
