/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt. */
#ifndef SWR_INPUT_BIND_H
#define SWR_INPUT_BIND_H

#include "rt.h"

enum { INPUT_LEFT = 256, INPUT_UP, INPUT_RIGHT, INPUT_DOWN, INPUT_ENTER, INPUT_BACKSPACE };

void input_bind_ini(const char* key, const char* value);
u64 input_key_bits(int key);
u64 input_pad_bits(u64 buttons);

#endif
