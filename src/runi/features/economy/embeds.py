EMBEDS = {
    "work_success": {
        "title": "⚒️ Work Complete",
        "description": "{flavor}",
        "fields": [
            ("Balance", "{balance:,} :Runes:", True)
        ],
        "color": "gold",
        "footer": "Runi • Economy | You can work again in {cooldown}."
    },

    "work_cooldown": {
        "title": "⏳ Still Tired",
        "description": "{flavor}",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "daily_claim": {
        "title": "🗓️ Daily Reward Claimed!",
        "fields": [
            ("Earned", "{earned:,} :Runes:", True),
            ("Balance", "{balance:,} :Runes:", True),
            ("Streak — Day {streak}", "{streak_bar}", False),
        ],
        "color": "gold",
        "footer": "Runi • Economy | {footer}"
    },

    "daily_already_claimed": {
        "title": "⏳ Already Claimed",
        "description": (
            "You've already claimed today's reward.\n"
            "Come back in {wait}."
        ),
        "color": "red",
        "footer": "Runi • Economy"
    },

    "balance": {
        "title": "💎 {username}'s Wallet",
        "fields": [
            ("Runes", "{runes:,} :Runes:", True),
            ("Daily Streak", "{daily_streak} 🔥", True),
        ],
        "thumbnail": "{avatar}",
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "coinflip_invalid_bet": {
        "description": "Bet must be greater than 0.",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "coinflip_result": {
        "title": "🪙 {result} — {outcome}",
        "description": "{description}",
        "fields": [
            ("Balance", "{balance:,} :Runes:", True)
        ],
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "slots_invalid_bet": {
        "description": "Bet must be greater than 0.",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "slots_spinning": {
        "title": "🎰 Spinning...",
        "description": "{slot1} {slot2} {slot3}",
        "color": "gold",
        "footer": "Runi • Economy",
    },

    "slots_result": {
        "title": "🎰 {outcome}",
        "description": "{slot1} {slot2} {slot3}\n\n{description}",
        "fields": [
            ("Balance", "{balance:,} :Runes:", True)
        ],
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "dice_rolling": {
        "title": "🎲 Rolling the dice...",
        "description": "{board}",
        "color": "gold",
        "footer": "Runi • Economy",
    },

    "dice_result": {
        "title": "🎲 {outcome}",
        "description": "{board}\n\n{description}",
        "fields": [
            ("Balance", "{balance:,} :Runes:", True)
        ],
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "richlist": {
        "title": ":Runes: Hall of Wealth",
        "description": "{content}",
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "highroller": {
        "title": "Hall of {type}",
        "description": "{content}",
        "color": "gold",
        "footer": "Runi • Economy | {footer}"
    },

    "gambling_totals": {
        "title": "🎲 All-Time Gambling Totals — {member}",
        "fields": [
            ("Total Won", ":Runes: {total_won:,}", False),
            ("Total Lost", ":Runes: {total_lost:,}", False),
            ("{net_label}", ":Runes: {net:,}", False),
        ],
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "give_invalid_amount": {
        "description": "Amount must be greater than 0.",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "give_self_transfer": {
        "title": "❌ Nice Try",
        "description": "You can't give Runes to yourself!",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "give_success": {
        "title": "💸 Runes Given!",
        "description": "Given **{amount:,} :Runes:** to **{receiver}**!",
        "fields": [
            ("Their new balance", "{balance:,} :Runes:", True)
        ],
        "color": "green",
        "footer": "Runi • Economy"
    },

    "giveall_success": {
        "title": "💰 Mass Distribution Complete!",
        "description": "Successfully distributed **{amount:,} :Runes:** to **{target}**!",
        "fields": [
            ("Members Rewarded", "{total_members}", True),
            ("Total Distributed", "{total_distributed:,} :Runes:", True),
        ],
        "color": "gold",
        "footer": "Runi • Economy"
    },

    "giveall_no_members": {
        "title": "❌ No Members Found",
        "description": "No members in **{target}** to reward.",
        "color": "red",
        "footer": "Runi • Economy"
    },

    "take_invalid_amount": {
        "description": "Amount must be greater than 0.",
        "color": "red",
        "footer": "Runi • Economy",
    },

    "take_insufficient_funds": {
        "title": "❌ Not Enough Runes",
        "description": "**{member}** only has **{balance:,}** :Runes:.",
        "color": "red",
        "footer": "Runi • Economy"
    },

    "take_success": {
        "title": "🔴 Runes Removed!",
        "description": "Took **{amount:,} :Runes:** from **{member}**!",
        "fields": [
            ("Their new balance", "{balance:,} :Runes:", True)
        ],
        "color": "red",
        "footer": "Runi • Economy"
    },

    "error_insufficient_funds": {
        "title": "❌ Not Enough Runes",
        "description": "You only have **{balance:,}** :Runes:.",
        "color": "red",
        "footer": "Runi • Economy"
    }
}