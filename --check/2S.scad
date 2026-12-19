// AO 2S envelope only. X right, Y down, Z into rack.
$fn=40;
difference() {
color("#dfe7eb") translate([0.0000,0.0000,-1.5000]) cube([9.8000,128.5000,1.5000]);
translate([4.9000,3.0000,-2.0000]) cylinder(d=3.2,h=3);
translate([4.9000,125.5000,-2.0000]) cylinder(d=3.2,h=3);
translate([6.9000,20.0000,-2.0000]) cylinder(d=5.6,h=3);
translate([6.9000,42.0000,-2.0000]) cylinder(d=5.6,h=3);
translate([4.9000,64.0000,-2.0000]) cylinder(d=5.6,h=3);
translate([4.9000,73.4000,-2.0000]) cylinder(d=2.2,h=3);
translate([4.9000,84.0000,-2.0000]) cylinder(d=5.6,h=3);
translate([4.9000,93.4000,-2.0000]) cylinder(d=2.2,h=3);
translate([4.9000,104.0000,-2.0000]) cylinder(d=5.6,h=3);
translate([3.0000,113.4000,-2.0000]) cylinder(d=2.2,h=3);
translate([6.8000,113.4000,-2.0000]) cylinder(d=2.2,h=3);
}
color("#8297a3") translate([4.9000,3.0000,-3.5000]) cylinder(d=5.5,h=2);
color("#8297a3") translate([4.9000,125.5000,-3.5000]) cylinder(d=5.5,h=2);
color("#188273") translate([1.6000,10.2500,1.0000]) cube([0.8000,108.0000,34.0000]);
color("#b74459") translate([2.4000,49.0000,25.4000]) cube([4.8000,7.9000,9.6000]);
color("#b74459") translate([3.0000,49.0000,35.0000]) cube([3.0000,7.9000,10.0000]);
color("#da9046") translate([2.4000,16.8500,2.0000]) cube([7.6500,6.3000,3.5000]);
color("#da9046") translate([6.9000,20.0000,-5.0000]) cylinder(d=5,h=7);
color("#da9046") translate([2.4000,38.8500,2.0000]) cube([7.6500,6.3000,3.5000]);
color("#da9046") translate([6.9000,42.0000,-5.0000]) cylinder(d=5,h=7);
color("#334c61") translate([2.4000,60.9500,0.0000]) cube([5.0000,6.1000,12.2000]);
color("#8297a3") translate([4.9000,64.0000,-2.0000]) cylinder(d=5,h=2);
color("#b7cad3") translate([4.9000,64.0000,-22.0000]) cylinder(d=8,h=20);
color("#ffe758") translate([4.9000,73.4000,-1.6000]) cylinder(d=1.8,h=2.6);
color("#334c61") translate([2.4000,80.9500,0.0000]) cube([5.0000,6.1000,12.2000]);
color("#8297a3") translate([4.9000,84.0000,-2.0000]) cylinder(d=5,h=2);
color("#b7cad3") translate([4.9000,84.0000,-22.0000]) cylinder(d=8,h=20);
color("#ffe758") translate([4.9000,93.4000,-1.6000]) cylinder(d=1.8,h=2.6);
color("#334c61") translate([2.4000,100.9500,0.0000]) cube([5.0000,6.1000,12.2000]);
color("#8297a3") translate([4.9000,104.0000,-2.0000]) cylinder(d=5,h=2);
color("#b7cad3") translate([4.9000,104.0000,-22.0000]) cylinder(d=8,h=20);
color("#ffe758") translate([3.0000,113.4000,-1.6000]) cylinder(d=1.8,h=2.6);
color("#ffe758") translate([6.8000,113.4000,-1.6000]) cylinder(d=1.8,h=2.6);
