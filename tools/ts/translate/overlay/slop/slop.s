// The translator asks Go which variables escape. Go can only build a program
// that uses this package if the functions without a body exist somewhere.
#include "textflag.h"

TEXT ·run(SB), NOSPLIT, $0
	RET

TEXT ·stop(SB), NOSPLIT, $0
	RET

TEXT ·openHeap(SB), NOSPLIT, $0
	RET

TEXT ·ownPart(SB), NOSPLIT, $0
	RET

TEXT ·runShared(SB), NOSPLIT, $0
	RET

TEXT ·Add(SB), NOSPLIT, $0
	RET

TEXT ·Claim(SB), NOSPLIT, $0
	RET

TEXT ·Wait(SB), NOSPLIT, $0
	RET

TEXT ·TextID(SB), NOSPLIT, $0
	RET

TEXT ·Wanted(SB), NOSPLIT, $0
	RET

TEXT ·Hash(SB), NOSPLIT, $0
	RET

TEXT ·Changes(SB), NOSPLIT, $0
	RET

TEXT ·Restart(SB), NOSPLIT, $0
	RET

TEXT ·save(SB), NOSPLIT, $0
	RET
