#include <vector>
#include <algorithm>
#include <cstdint>
extern "C" void count(int n,int v,int* buf,int cap,int* out){
 std::vector<int> last(v,-cap-1), recency;
 int misses=0,lru=0;
 for(int k=0;k<n;k++){
  int i=buf[k];
  if(misses-last[i]>cap) last[i]=misses++;
  auto end=recency.end(),it=std::find(recency.begin(),end,i);
  if(it==end){++lru; if(recency.size()==cap) recency.pop_back();}
  else recency.erase(it);
  recency.insert(recency.begin(),i);
 }
 out[0]=misses;out[1]=lru;
}
