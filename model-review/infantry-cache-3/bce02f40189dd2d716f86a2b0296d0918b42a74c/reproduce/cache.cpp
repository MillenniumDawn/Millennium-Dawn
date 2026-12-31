#include <vector>
#include <algorithm>
extern "C" void misses(int* ix, int count, int N,int k,int* out){
 std::vector<int> prev(N,-1), next(N,-1), fifo(k,-1);
 std::vector<bool> seen(N,false), in(N,false);
 int head=-1,tail=-1,pos=0,size=0;
 for(int p=0;p<count;++p){
  int j=ix[p];
  if(!in[j]){
   out[0]++;
   if(fifo[pos]!=-1)in[fifo[pos]]=false;
   fifo[pos]=j;pos=(pos+1)%k;in[j]=true;
  }
  if(j==head)continue;
  if(seen[j]){
   next[prev[j]]=next[j];
   if(next[j]!=-1)prev[next[j]]=prev[j];else tail=prev[j];
  }else{
   out[1]++;
   if(size==k){seen[tail]=false;tail=prev[tail];next[tail]=-1;}
   else size++;
   seen[j]=true;
  }
  prev[j]=-1;next[j]=head;
  if(head!=-1)prev[head]=j;else tail=j;
  head=j;
 }
}
