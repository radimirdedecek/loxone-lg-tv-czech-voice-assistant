import numpy as np
from datetime import datetime, timedelta

# Known points           CEZ_DATE     READ_DATE     VT    NT
consumption = np.array([
                      ["31.08.2026", "03.09.2026", 252, 1522],
                      ["31.07.2026", "05.08.2026", 176, 1106],
                      ["30.06.2026", "06.07.2026", 113,  706],
                      ])

dates_target = consumption[:, 0]
dates_known = consumption[:, 1]
VT = consumption[:, 2].astype(int)
NT = consumption[:, 3].astype(int)

# Convert dates to relative day counts
t0 = datetime.strptime(dates_known[0], "%d.%m.%Y")
x_known = np.array([(datetime.strptime(d, "%d.%m.%Y") - t0).days for d in dates_known])

# Fit degree 2 polynomial
poly_VT = np.poly1d(np.polyfit(x_known, VT, 2))
poly_NT = np.poly1d(np.polyfit(x_known, NT, 2))

# # Automatically generate target dates (last day of previous month)
# dates_target = [
#     (datetime.strptime(d, "%d.%m.%Y").replace(day=1) - timedelta(days=1)).strftime("%d.%m.%Y")
#     for d in dates_known
# ]

x_target = [(datetime.strptime(d, "%d.%m.%Y") - t0).days for d in dates_target]

print("CEZ_DATE   READ_DATE     VT     NT")
print("-----------------------------------")
for d1, d2, x in zip(dates_target, dates_target, x_target):
    print(f"{d1} {d2} {poly_VT(x):6.0f} {poly_NT(x):6.0f}")
    
