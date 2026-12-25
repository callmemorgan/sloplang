# Wall off the flag alone. Draw a tree to its left. The page counts the tree as two squares.
74s/(nat_le\(.*)$/(nat_le(1n, y) \&\& \1)/
78s/^  (.*)$/  (\1) || (nat_eq(x, flag_x()) \&\& nat_eq(y, flag_y()))/
172s/wall\(x, y\), "#"/is_flag, "F"/
173s/is_flag, "F"/wall(x, y), "#"/
174s/"\."/pick(String, nat_eq(x, 0n) \&\& nat_eq(y, flag_y()), "🌲", ".")/
