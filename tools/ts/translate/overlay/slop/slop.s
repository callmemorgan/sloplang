// The translator asks Go which variables escape. Go can only build a program
// that uses this package if the functions without a body exist somewhere.
#include "textflag.h"

TEXT ·run(SB), NOSPLIT, $0
	RET
