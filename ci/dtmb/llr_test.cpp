#include "dect2/dtmb/dtmb_map.h"
#include <cmath>
#include <cassert>
#include <algorithm>
#include <limits>
int main() {
 using namespace dect2; using namespace dect2::dtmb;
 for (auto m : {Mapping::Qam4,Mapping::Qam16,Mapping::Qam32,Mapping::Qam64}) {
  auto pts=qamPoints(m); int n=qamCount(m), bits=bitsPerSymbol(m);
  for(int l=0;l<n;l++) for(float v:{0.01f,0.1f,1.f}) {
   cf32 x(pts[l].re,pts[l].im); float a[6],b[6];
   demapSymbol(m,x,v,a); demapBlock(m,&x,&v,1,b);
   for(int k=0;k<bits;k++) {
    float d[2]={1e30f,1e30f};
    for(int j=0;j<n;j++) {int bit=(j>>k)&1; d[bit]=std::min(d[bit],std::norm(x-cf32(pts[j].re,pts[j].im)));}
    float expected=(d[1]-d[0])/v;
    assert(std::abs(a[k]-expected)<0.001f*(1+std::abs(expected)));
    assert((b[k]>0)==(!(l&(1<<k))));
    assert(std::abs(b[k]-expected)<0.08f*(1+std::abs(expected)));
   }
  }
 }
}
