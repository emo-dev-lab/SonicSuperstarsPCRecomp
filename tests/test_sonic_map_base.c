/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "../runtime/shader.h"

u32 g_loop_limit=16384, g_sm86_rets[64], g_sm86_nrets, g_sm86_nnmap;
u32 g_sm86_brxb_base[64], g_sm86_brxb_idx[64], g_sm86_nbrxb, *g_sm86_nmap;
int g_texoff_emul;

static char* copy(const char* s){ size_t n=strlen(s)+1; char* p=malloc(n); assert(p); memcpy(p,s,n); return p; }

int main(void){
  const char* marker="r0 = floatBitsToUint((uintBitsToFloat(r0) + uintBitsToFloat(r3)));";
  char* s=copy(marker);
  assert(shader_sonic_map_base(&s)==1);
  assert(strstr(s,"frag_color0 = vec4(uintBitsToFloat(r0),uintBitsToFloat(r1),uintBitsToFloat(r2),1.0); return;\n")==s);
  assert(strstr(s,marker));
  free(s);
  s=copy("different shader"); char* original=s;
  assert(shader_sonic_map_base(&s)==0 && s==original && !strcmp(s,"different shader"));
  free(s);
  size_t n=strlen(marker);
  s=malloc(n*2+1); assert(s); memcpy(s,marker,n); memcpy(s+n,marker,n+1);
  original=s; assert(shader_sonic_map_base(&s)==0 && s==original);
  free(s);
  puts("PASS: Sonic map base-lighting compatibility");
  return 0;
}
