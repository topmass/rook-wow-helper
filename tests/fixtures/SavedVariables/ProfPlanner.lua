
ProfPlannerDB = {
["lastProfession"] = "Tailoring",
["quiet"] = true,
["itemNames"] = {
[900001] = "Soft Weave",
[900002] = "Spool of Thread",
[900003] = "Bolt of Soft Weave",
},
["needs"] = {
["Echo Five-Elsewhere"] = {
["Tailoring"] = {
["skill"] = 1,
["target"] = 75,
["step"] = "Wrong Realm Wrap",
},
},
["Echo Five-91"] = {
["Alchemy"] = {
["skill"] = 3,
},
["Cooking"] = {
["skill"] = 40,
["target"] = 75,
["step"] = "Spiced Stew",
["items"] = {
[900009] = {
["need"] = 10,
["buy"] = 10,
},
},
},
["Tailoring"] = {
["skill"] = 82,
["target"] = 150,
["step"] = "Soft Gloves",
["items"] = {
[900001] = {
["need"] = 60,
["buy"] = 45,
["stepNeed"] = 12,
},
[900002] = {
["need"] = 8,
["buy"] = 8,
},
[900003] = {
["need"] = 6,
["buy"] = 0,
["craft"] = 6,
},
[900004] = {
["need"] = 4,
["buy"] = 0,
},
[900010] = {
["need"] = 20,
["buy"] = 20,
},
[900011] = {
["need"] = 19,
["buy"] = 19,
},
[900012] = {
["need"] = 18,
["buy"] = 18,
},
[900013] = {
["need"] = 17,
["buy"] = 17,
},
[900014] = {
["need"] = 16,
["buy"] = 16,
},
[900015] = {
["need"] = 15,
["buy"] = 15,
},
[900016] = {
["need"] = 14,
["buy"] = 14,
},
},
},
},
["Delta Four-91"] = {
["Tailoring"] = {
["skill"] = 5,
["target"] = 75,
["step"] = "Other Character Wrap",
},
},
},
["professions"] = {
["Tailoring"] = {
["shopTarget"] = 150,
["frozen"] = {
["Echo Five-91"] = {
["segments"] = {
{
["recipe"] = "Plain Wrap",
["from"] = 70,
["to"] = 80,
},
{
["recipe"] = "Soft Gloves",
["from"] = 80,
["to"] = 95,
},
{
["recipe"] = "Soft Vest",
["from"] = 95,
["to"] = 110,
},
{
["recipe"] = "Soft Cloak",
["from"] = 110,
["to"] = 125,
},
{
["recipe"] = "Soft Robe",
["from"] = 125,
["to"] = 140,
},
},
["to"] = 140,
["at"] = 1795000000,
},
},
},
["Cooking"] = {
["keptStep"] = {
["Echo Five-91"] = {
["recipe"] = "Spiced Stew",
["from"] = 35,
["to"] = 55,
["reagents"] = {
{
900009,
2,
},
},
},
},
},
},
}
