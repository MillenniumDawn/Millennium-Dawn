#include <cmath>
#include <algorithm>
#include <numeric>
#include <vector>
using namespace std;
struct V{double x,y,z;V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}double dot(V b)const{return x*b.x+y*b.y+z*b.z;}};
struct T{
 V p[3];
 V normal()const{return (p[1]-p[0]).cross(p[2]-p[0]);}
 bool bbox(const T& b)const{
  for(auto k:{&V::y,&V::z}){
   double lo=min({p[0].*k,p[1].*k,p[2].*k}),hi=max({p[0].*k,p[1].*k,p[2].*k});
   if(max({b.p[0].*k,b.p[1].*k,b.p[2].*k})<lo||min({b.p[0].*k,b.p[1].*k,b.p[2].*k})>hi)return false;
  }
  return true;
 }
 bool projects(const T& b)const{
  auto n=normal();double len=sqrt(n.dot(n));if(len==0)return false;
  for(auto q:b.p)if(abs(n.dot(q-p[0]))>1e-6*len)return false;
  for(int i=0;i<3;i++){
   auto axis=n.cross(p[(i+1)%3]-p[i]);
   double top=-1e100;
   for(auto q:b.p)top=max(top,axis.dot(q-p[i]));
   if(top<=1e-9*sqrt(axis.dot(axis)))return false;
  }
  return true;
 }
};
extern "C" void group(T* t,int n,int* parent){
 vector<int> order(n);
 iota(order.begin(),order.end(),0);iota(parent,parent+n,0);
 auto root=[&](int i){while(parent[i]!=i)i=parent[i];return i;};
 auto lo=[&](int i){auto p=t[i].p;return min({p[0].x,p[1].x,p[2].x});};
 sort(order.begin(),order.end(),[&](int a,int b){return lo(a)<lo(b);});
 for(int i=0;i<n;i++){
  int a=order[i];auto p=t[a].p;double end=max({p[0].x,p[1].x,p[2].x});
  for(int j=i+1;j<n;j++){
   int b=order[j];if(lo(b)>end)break;
   if(t[a].bbox(t[b])&&t[a].projects(t[b])&&t[b].projects(t[a]))parent[root(a)]=root(b);
  }
 }
 for(int i=0;i<n;i++)parent[i]=root(i);
}
