/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "render_scale.h"
#include <assert.h>

static void interval(unsigned lo, unsigned hi, float scale, unsigned start, unsigned length){
  unsigned actual_start, actual_length;
  swr_scaled_interval(lo,hi,scale,&actual_start,&actual_length);
  assert(actual_start==start && actual_length==length);
}

int main(void){
  assert(swr_rt_scale(1,720,3.0f)==1.0f);
  assert(swr_rt_scale(1280,1,3.0f)==1.0f);
  assert(swr_rt_scale(1280,720,2.0f)==2.0f);
  assert(swr_scaled_dim(1280,2.0f)==2560);
  assert(swr_scaled_dim(1,0.5f)==1);
  interval(3,8,1.0f,3,5);
  interval(0,1,1.5f,0,2);
  interval(1,2,1.5f,2,1);
  interval(2,3,1.5f,3,2);
  interval(1,1,1.5f,2,0);
  interval(5,3,1.5f,8,0);
  interval(1,2,0.5f,1,0);
  return 0;
}
