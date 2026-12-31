#include <vector>
#include <algorithm>
#include <cstdint>
extern "C" void count(int n, int stride, int* indices,int* out) {

 int vertices=*std::max_element(indices,indices+n)+1;
 std::vector<int> last(vertices),tree(n+1);
 int live=0;
 for(int i=1;i<=n;i++){
   int &prev=last[indices[i-1]],distance=100000000;
   if(prev){
     distance=live;
     for(int j=prev;j>0;j-=j&-j)distance-=tree[j];
     for(int j=prev;j<=n;j+=j&-j)tree[j]--;
   }else live++;
   for(int j=0;j<6;j++)out[j*2+1]+=(distance>=(8<<j));
   for(int j=prev=i;j<=n;j+=j&-j)tree[j]++;
 }
 for(int size:{8,16,32,64,128,256}){
  std::vector<int> age(vertices,-size);
  int misses=0;
  for(int i=0;i<n;i++){
   int &a=age[indices[i]];
   if(misses-a>=size)a=++misses;
  }
  *out=misses;out+=2;
 }
 for(int size:{4096,8192,16384}){
  std::vector<int> tag(size/64,-1); int bytes=0;
  for(int i=0;i<n;i++)for(int j=indices[i]*stride/64;j<=((indices[i]+1)*stride-1)/64;j++){
    auto &slot=tag[j%tag.size()];if(slot!=j){slot=j;bytes+=64;}
  }
  *out++=bytes;
 }
}
