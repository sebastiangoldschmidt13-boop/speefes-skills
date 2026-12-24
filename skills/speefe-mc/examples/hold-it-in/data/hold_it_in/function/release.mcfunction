scoreboard players set @s sz.level 1
execute if score @s sz.hold matches 30.. run scoreboard players set @s sz.level 2
execute if score @s sz.hold matches 70.. run scoreboard players set @s sz.level 3
execute if score @s sz.hold matches 130.. run scoreboard players set @s sz.level 4
tag @s add sz.me
# which way does the nose point: a marker ten blocks ahead, minus here
execute anchored eyes positioned ^ ^ ^ run summon minecraft:marker ~ ~ ~ {Tags:["sz.a"]}
execute anchored eyes positioned ^ ^ ^10 run summon minecraft:marker ~ ~ ~ {Tags:["sz.b"]}
execute store result score #x sz.n run data get entity @n[type=minecraft:marker,tag=sz.b] Pos[0] 100
execute store result score #z sz.n run data get entity @n[type=minecraft:marker,tag=sz.b] Pos[2] 100
execute store result score #x0 sz.n run data get entity @n[type=minecraft:marker,tag=sz.a] Pos[0] 100
execute store result score #z0 sz.n run data get entity @n[type=minecraft:marker,tag=sz.a] Pos[2] 100
scoreboard players operation #x sz.n -= #x0 sz.n
scoreboard players operation #z sz.n -= #z0 sz.n
kill @e[type=minecraft:marker,tag=sz.a]
kill @e[type=minecraft:marker,tag=sz.b]
execute if score @s sz.level matches 1 run function hold_it_in:one
execute if score @s sz.level matches 2 run function hold_it_in:two
execute if score @s sz.level matches 3 run function hold_it_in:three
execute if score @s sz.level matches 4 run function hold_it_in:four
tag @s remove sz.me
