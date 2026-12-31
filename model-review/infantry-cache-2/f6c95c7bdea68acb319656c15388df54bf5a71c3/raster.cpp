#include <cmath>
#include <algorithm>
extern "C" void draw(int count,int size,const int *faces,const double* points,int* ids,double* depth){
 for(int f=0;f<count;f++){
  const double *a=points+3*faces[3*f],*b=points+3*faces[3*f+1],*c=points+3*faces[3*f+2];
  double dx=b[0]-a[0],dy=b[1]-a[1],ex=c[0]-a[0],ey=c[1]-a[1],area=dx*ey-dy*ex;
  if(area>=0)continue;
  int minx=std::max(0,(int)ceil(std::min({a[0],b[0],c[0]})-.5)),maxx=std::min(size-1,(int)floor(std::max({a[0],b[0],c[0]})-.5));
  int miny=std::max(0,(int)ceil(std::min({a[1],b[1],c[1]})-.5)),maxy=std::min(size-1,(int)floor(std::max({a[1],b[1],c[1]})-.5));
  for(int y=miny;y<=maxy;y++)for(int x=minx;x<=maxx;x++){
    double u=((x+.5-a[0])*ey-(y+.5-a[1])*ex)/area,v=((y+.5-a[1])*dx-(x+.5-a[0])*dy)/area;
    if(u< -1.e-9||v< -1.e-9||u+v>1+1.e-9)continue;
    double z=a[2]+u*(b[2]-a[2])+v*(c[2]-a[2]);
    int i=y*size+x;
    if(z<depth[i]){depth[i]=z;ids[i]=f;}
  }
 }
}
