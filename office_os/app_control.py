def view(company, numbers, gate, paused, frozen):
    """Return the Mission control screen dict."""
    day = company.get("day", "")
    scored = company.get("scored", False)
    
    # Build today's entries map by team
    today_map = {}
    for entry in company.get("today", []):
        today_map[entry.get("team")] = entry
    
    # Parse paused lists
    paused_teams = set()
    paused_workers = set()
    for p in paused:
        if p.startswith("team:"):
            paused_teams.add(p[5:])
        elif p.startswith("worker:"):
            paused_workers.add(p[7:])
    
    # a worker may be on another team's job, so look through every team's running jobs
    everything_running = [job for t in company.get("teams", []) for job in t.get("running", [])]
    teams_out = []
    all_workers = []  # (worker_dict, team_paused, frozen)
    
    for team_data in company.get("teams", []):
        team_name = team_data.get("team", "")
        head = team_data.get("head", "")
        does = team_data.get("goal", "")  # description
        waiting = team_data.get("waiting", 0)
        running = team_data.get("running", [])
        worker_names = team_data.get("workers", [])
        
        team_paused = team_name in paused_teams
        
        # Today's entry for this team
        today_entry = today_map.get(team_name, {})
        target_val = today_entry.get("target")
        set_by = today_entry.get("set_by", "")
        
        # Current number for this team
        now_val = numbers.get(team_name)
        
        # Build goal dict
        goal = {
            "number": team_data.get("number", ""),
            "target": int(target_val) if isinstance(target_val, (int, float)) and target_val is not None else None,
            "now": int(now_val) if (not frozen and isinstance(now_val, (int, float)) and now_val is not None) else None,
            "hit": today_entry.get("hit"),
            "why": today_entry.get("why") or "",
            "yours": set_by == "owner"
        }
        
        # Build workers
        workers_out = []
        for wname in worker_names:
            worker_paused = wname in paused_workers
            # Busy if any running job has this worker and not frozen
            busy = False
            job_id = None
            job_title = ""
            if not frozen:
                for job in everything_running:
                    if job.get("worker") == wname:
                        busy = True
                        job_id = job.get("id")
                        job_title = job.get("title", "")
                        break
            worker_dict = {
                "name": wname,
                "busy": busy,
                "job": job_id,
                "title": job_title,
                "paused": worker_paused
            }
            workers_out.append(worker_dict)
            all_workers.append((worker_dict, team_paused))
        
        team_info = {
            "team": team_name,
            "head": head,
            "does": does,
            "waiting": waiting,
            "paused": team_paused,
            "goal": goal,
            "workers": workers_out
        }
        teams_out.append(team_info)
    
    # At work: the workers with a running job; nobody is while Office is frozen
    at_work = 0
    for worker_dict, team_paused in all_workers:
        if worker_dict["busy"]:
            at_work += 1
    
    # Handovers
    handovers_out = []
    for h in company.get("handovers", []):
        handovers_out.append({
            "job": h.get("job"),
            "title": h.get("title", ""),
            "from": h.get("from", ""),
            "to": h.get("to", ""),
            "at": h.get("at")
        })
    
    # Gate
    gate_out = []
    for g in gate:
        gate_out.append({
            "id": g.get("id"),
            "title": g.get("title", "")
        })
    
    return {
        "day": day,
        "scored": scored,
        "frozen": frozen,
        "at_work": at_work,
        "teams": teams_out,
        "handovers": handovers_out,
        "gate": gate_out
    }
