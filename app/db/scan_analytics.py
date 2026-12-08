async def summarize_scans(collection, scan_filter: dict) -> dict:
    country = {"$ifNull": ["$country", ""]}
    cursor = collection.aggregate([
        {"$match": scan_filter},
        {"$facet": {
            "total": [{"$count": "count"}],
            "visitors": [
                {"$match": {"ip_address": {"$type": "string", "$ne": ""}}},
                {"$group": {"_id": "$ip_address"}},
                {"$count": "count"},
            ],
            "countries": [
                {"$group": {
                    "_id": {"$cond": [{"$eq": [country, ""]}, "Unknown", country]},
                    "count": {"$sum": 1},
                }},
                {"$sort": {"count": -1, "_id": 1}},
                {"$project": {"_id": 0, "country": "$_id", "count": 1}},
            ],
        }},
    ])
    summaries = await cursor.to_list(length=1)
    summary = summaries[0] if summaries else {"total": [], "visitors": [], "countries": []}

    return {
        "total_scans": summary["total"][0]["count"] if summary["total"] else 0,
        "unique_scans": summary["visitors"][0]["count"] if summary["visitors"] else 0,
        "top_countries": summary["countries"],
    }
