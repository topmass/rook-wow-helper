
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
},
["to"] = 110,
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
