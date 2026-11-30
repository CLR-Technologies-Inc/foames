(* Copyright 2026 CLR Technologies Inc.

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.

   SPDX-License-Identifier: Apache-2.0 *)

(* Colour sorting line for the FoaMES example in examples/open-industry-sorting-line.

   Written for the Open Industry Project simulator's PLC panel (IEC 61131-3 Structured Text).
   A spawner drops green and red boxes on one belt. A colour sensor reads each box; a red box
   latches a reject, and when the box reaches the diverter eye the diverter strokes it onto the
   reject spur. Green boxes ride on to the good outfeed. A photo eye blocked for 2 s while the
   belt runs is a jam: it latches JamAlarm and stops the line until Reset.

   What FoaMES reads (each is an OPC UA node ns=1;s=Main.<name> and an MQTT topic
   oip/tags/Main/<name>; see README.md for the full tag map):

     LineState    INT   0 idle, 1 running, 2 down (jam)            -> State
     GoodOut      INT   boxes out of the good outfeed (running)    -> Count good
     RejectOut    INT   boxes off the reject spur (running)        -> Count scrap
     Strokes.CV   INT   diverter strokes (running)                 -> Count strokes (diverter)
     LastGap      TIME  ms between the last two boxes at the diverter -> Measurement, for SPC
     GapSeq       DINT  number of gaps measured                    -> when to take LastGap
     JamAlarm     BOOL  latched jam                                -> Alarm

   The scene's parts feed Eye, DivertEye, ColorCode, BeltRunning, GoodOut and RejectOut.
   Start, Stop and Reset are for an operator (the simulator's push buttons or the watch table);
   FoaMES never writes them.

   It assumes the colour sensor sits close enough to the diverter eye (0.5 m or less) that no
   second box comes between them: at the spawner's default feed the boxes are about 2 m apart. *)
PROGRAM Main
VAR
  (* operator *)
  Start : BOOL;
  Stop : BOOL;
  Reset : BOOL;
  (* fed by the scene *)
  Eye : BOOL;           (* jam eye, mid-belt *)
  DivertEye : BOOL;     (* eye at the diverter *)
  ColorCode : INT;      (* colour sensor: 1 = first colour (green), 2 = second (red), 0 = none *)
  BeltRunning : BOOL;   (* belt feedback *)
  GoodOut : INT;        (* good despawner count *)
  RejectOut : INT;      (* reject despawner count *)
  (* driven by this program *)
  BeltRun : BOOL;
  Infeed : BOOL;
  Divert : BOOL;
  JamAlarm : BOOL;
  LineState : INT;
  LastGap : TIME;
  GapSeq : DINT;
  (* internal *)
  Blocked : TON;
  SawRed : R_TRIG;
  AtDiverter : R_TRIG;
  Stroke : TP;
  Strokes : CTU;
  GapTimer : TON;
  RejectPending : BOOL;
  SeenOne : BOOL;
END_VAR

(* Jam: the eye blocked for 2 s while the belt runs. Reset clears it only once the eye is clear,
   so the line cannot restart into the same obstruction. *)
Blocked(IN := Eye AND BeltRun, PT := T#2s);
IF Reset AND NOT Eye THEN
  JamAlarm := FALSE;
END_IF;
IF Blocked.Q THEN
  JamAlarm := TRUE;
END_IF;

BeltRun := (BeltRun OR Start) AND NOT Stop AND NOT JamAlarm;
Infeed := BeltRun;

(* Sorting: a red box latches a reject; the diverter strokes when that box reaches its eye. *)
SawRed(CLK := ColorCode = 2);
IF SawRed.Q THEN
  RejectPending := TRUE;
END_IF;
AtDiverter(CLK := DivertEye);
Stroke(IN := AtDiverter.Q AND RejectPending, PT := T#800ms);
IF AtDiverter.Q AND RejectPending THEN
  RejectPending := FALSE;
END_IF;
Divert := Stroke.Q;
Strokes(CU := Stroke.Q, R := FALSE, PV := 32767);

(* The time between two boxes at the diverter eye, which sees every box: a measurement per box,
   for an SPC chart. GapSeq counts the gaps, so a reader can tell two equal gaps apart. The first
   box after Play has no gap before it. The timer is brought up to this scan before it is read,
   and restarted in the same scan, so a gap is edge to edge with no scan lost. *)
GapTimer(IN := TRUE, PT := T#1h);
IF AtDiverter.Q THEN
  IF SeenOne THEN
    LastGap := GapTimer.ET;
    GapSeq := GapSeq + 1;
  END_IF;
  SeenOne := TRUE;
  GapTimer(IN := FALSE);
  GapTimer(IN := TRUE, PT := T#1h);
END_IF;

(* One state for OEE: down on a jam, running while the belt really moves, idle otherwise. *)
IF JamAlarm THEN
  LineState := 2;
ELSIF BeltRun AND BeltRunning THEN
  LineState := 1;
ELSE
  LineState := 0;
END_IF;
END_PROGRAM
