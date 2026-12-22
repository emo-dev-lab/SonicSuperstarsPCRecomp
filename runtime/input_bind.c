/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt. */
#include "input_bind.h"
#include <ctype.h>

typedef struct { const char* name; int bit, original, alternate, key; } KeyBind;
static KeyBind keys[]={
  {"key_a",0,'x',' ','x'}, {"key_b",1,'z',0,'z'}, {"key_x",2,'c',0,'c'}, {"key_y",3,'v',0,'v'},
  {"key_l",6,'q',0,'q'}, {"key_r",7,'e',0,'e'}, {"key_zl",8,'1',0,'1'}, {"key_zr",9,'3',0,'3'},
  {"key_plus",10,INPUT_ENTER,0,INPUT_ENTER}, {"key_minus",11,INPUT_BACKSPACE,0,INPUT_BACKSPACE},
  {"key_left",12,INPUT_LEFT,0,INPUT_LEFT}, {"key_up",13,INPUT_UP,0,INPUT_UP},
  {"key_right",14,INPUT_RIGHT,0,INPUT_RIGHT}, {"key_down",15,INPUT_DOWN,0,INPUT_DOWN},
  {"key_lstick_left",40,'a',0,'a'}, {"key_lstick_up",41,'w',0,'w'},
  {"key_lstick_right",42,'d',0,'d'}, {"key_lstick_down",43,'s',0,'s'},
  {"key_rstick_left",44,'j',0,'j'}, {"key_rstick_up",45,'i',0,'i'},
  {"key_rstick_right",46,'l',0,'l'}, {"key_rstick_down",47,'k',0,'k'}
};
static const char* pad_names[]={
  "pad_a","pad_b","pad_x","pad_y","pad_lstick","pad_rstick","pad_l","pad_r",
  "pad_zl","pad_zr","pad_plus","pad_minus","pad_left","pad_up","pad_right","pad_down"
};
static int pad_sources[]={0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};

static int key_value(const char* value){
  if(value[0] && !value[1] && isalnum((unsigned char)value[0])) return tolower((unsigned char)value[0]);
  if(!strcmp(value,"space")) return ' ';
  if(!strcmp(value,"left")) return INPUT_LEFT;
  if(!strcmp(value,"up")) return INPUT_UP;
  if(!strcmp(value,"right")) return INPUT_RIGHT;
  if(!strcmp(value,"down")) return INPUT_DOWN;
  if(!strcmp(value,"enter")) return INPUT_ENTER;
  if(!strcmp(value,"backspace")) return INPUT_BACKSPACE;
  return -1;
}

void input_bind_ini(const char* key, const char* value){
  for(unsigned i=0;i<sizeof keys/sizeof keys[0];i++) if(!strcmp(key,keys[i].name)){
    int n=key_value(value);
    if(n<0) WARN("input: invalid binding %s=%s\n",key,value);
    else keys[i].key=n;
    return;
  }
  for(unsigned i=0;i<sizeof pad_sources/sizeof pad_sources[0];i++) if(!strcmp(key,pad_names[i])){
    char* end; long n=strtol(value,&end,10);
    if(!value[0] || *end || n<0 || n>=16) WARN("input: invalid binding %s=%s\n",key,value);
    else pad_sources[i]=(int)n;
    return;
  }
}

u64 input_key_bits(int key){
  u64 bits=0;
  for(unsigned i=0;i<sizeof keys/sizeof keys[0];i++)
    if(key==keys[i].key || (keys[i].key==keys[i].original && keys[i].alternate && key==keys[i].alternate))
      bits|=1ull<<keys[i].bit;
  return bits;
}

u64 input_pad_bits(u64 buttons){
  u64 result=buttons&~0xffffull;
  for(unsigned i=0;i<sizeof pad_sources/sizeof pad_sources[0];i++)
    if(buttons & (1ull<<pad_sources[i])) result|=1ull<<i;
  return result;
}
