/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt. */
#include "input_bind.h"
#include <assert.h>

static int warnings;
void logf_(int level, const char* format, ...){ (void)level; (void)format; warnings++; }

int main(void){
  assert(input_key_bits('x') == 1ull);
  assert(input_key_bits(' ') == 1ull);
  assert(input_key_bits(INPUT_LEFT) == (1ull<<12));
  assert(input_key_bits('w') == (1ull<<41));
  assert(input_pad_bits(0xa55a) == 0xa55a);
  input_bind_ini("key_a", "2");
  assert(input_key_bits('x') == 0);
  assert(input_key_bits(' ') == 0);
  assert(input_key_bits('2') == 1ull);
  input_bind_ini("pad_a", "1");
  input_bind_ini("pad_b", "0");
  assert(input_pad_bits(1) == 2);
  assert(input_pad_bits(2) == 1);
  input_bind_ini("pad_a", "20");
  input_bind_ini("key_a", "invalid");
  assert(warnings == 2);
  assert(input_pad_bits(2) == 1);
  assert(input_key_bits('2') == 1ull);
  return 0;
}
