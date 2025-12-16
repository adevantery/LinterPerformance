# Requirement
EnergiBridge.exe
LibreHardwareMonitor.sys

# Rapl tool: from admistrator command prompt:

Open "Windows Security" (this is the new hub/home of Defender)
Go to "Virus & threat protection" on the left sidebar
Click "Protection history"
"Allow" 

copy LibreHardwareMonitor.sys in "C:\Tools\EnergiBridge\LibreHardwareMonitor.sys"

check with: dir C:\Tools\EnergiBridge\LibreHardwareMonitor.sys


sc create rapl type=kernel binPath="C:\Tools\EnergiBridge\LibreHardwareMonitor.sys"
sc start rapl

sc stop rapl
sc delete rapl


C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark

# Compile main.cpp:

g++ -O2 main.cpp -o build/test.exe


# How to run it: from admistrator command prompt
python measure.py


