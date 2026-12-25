# Double pendulum cart: models for the 3D visualizer

Units: STL files are in millimetres. Masses in kg, centres of mass in m, inertias in kg m^2 (about each group's own centre of mass, in that group's frame axes).

World frame W (the table): X along the rail, positive toward the motor end. Y horizontal, positive away from the person (the pendulum hangs in front, at negative Y). Z up. The table top is z = 0 and the rail's centre is x = 0.

| File | Frame origin, in W at home | Moves how |
|---|---|---|
| rail.stl | W origin | fixed (2040 extrusion and the MGN12 rail on its front face) |
| base_static.stl | W origin | fixed (feet, end brackets, motor, belt, switches, bumpers, electronics box) |
| cart.stl | shoulder pivot, (x_cart, 0, 120) mm | translates along +X by x_cart; the bumpers stop it at ±470 mm |
| link1.stl | shoulder pivot | rotates about +Y through the pivot by theta1 |
| link2.stl | elbow, at (0, 0, 300) mm in link1's frame | rotates about +Y through the elbow by (theta2 - theta1) |

Angles: theta1 and theta2 are absolute, measured from straight up, positive tipping toward +X. That matches the sim's convention: a right-handed turn about +Y takes +Z toward +X. The elbow sensor on hardware reads the relative angle theta2 - theta1.

To pose it: cart = T(x_cart, 0, 120); link1 = cart * Ry(theta1); link2 = link1 * T(0, 0, 300 mm) * Ry(theta2 - theta1).

Joint geometry:
- Shoulder axis: along +Y at height z = 120 mm. Link 1 swings in the plane y = -63 mm.
- Elbow axis: along +Y, 300 mm from the shoulder (l1 = 0.300 m). Link 2 swings in the plane y = -79 mm, in front of link 1, so both can turn all the way round.
- Link 2 tip: 300 mm from the elbow (l2 = 0.300 m), about 301 mm to the end of the rubber cap.
- Rail: 1250 mm 2040 extrusion, top at z = 70 mm, with a 1000 mm MGN12 rail on its front face (centre z = 40 mm) and one MGN12H carriage under the cart. Keep software travel within ±440 mm. The limit switches trip at about ±450 mm (a flag behind the rail rides over their rollers), and the rubber bumpers stop the cart at ±470 mm, with the carriage still 7 mm inside the rail ends.

Mass properties from the CAD (dimensions.json has the full inertia matrices and the parts in each group):

| Group | Mass | COM in its frame | Inertia about COM, about the swing axis (Iyy) |
|---|---|---|---|
| cart (with MGN12H carriage, 608s, encoder, slip ring) | 0.353 kg | (0, -0.021, -0.035) m | 6.8e-4 kg m^2 |
| link1 (hub, shaft, printed beam, elbow block, 625s, sensor) | 0.093 kg | (0, -0.061, 0.154) m, so lc1 = 0.154 m | 1.48e-3 kg m^2 |
| link2 (hub, shaft, magnet, printed beam, tip cap) | 0.064 kg | (0, -0.078, 0.110) m, so lc2 = 0.110 m | 7.4e-4 kg m^2 |

Caveats: printed parts are counted as solid PETG or TPU. The link beams print nearly solid, so they're close; the hubs and blocks print at 60% infill and the cart at 80%, so those run high. The motor rotor's reflected inertia is not in the cart: for a 48 mm NEMA 17 (about 82 g cm^2) through the 20-tooth pulley it adds about 0.20 kg of equivalent cart mass. Weigh the real parts and treat these as nominals.
