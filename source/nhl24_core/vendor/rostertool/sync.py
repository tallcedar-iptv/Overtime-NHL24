"""NHL 24 roster sync: pull live NHL rosters and move players to their real teams.

Usage:
  python sync.py --savedata <...\\savedata\\CUSA37933> --base RosterCustom3 --out RosterCustom9 [--cache rosters.json] [--dry-run]
The base roster must have been saved by the game itself (Roster > Save Roster in-game).
"""
import argparse, collections, json, os, shutil, sys, unicodedata

TRI_TEAM0 = {'ANA':0,'WPG':1,'BOS':2,'BUF':3,'CGY':4,'CAR':5,'CHI':6,'COL':7,'CBJ':8,'DAL':9,'DET':10,'EDM':11,
             'FLA':12,'LAK':13,'MIN':14,'MTL':15,'NSH':16,'NJD':17,'NYI':18,'NYR':19,'OTT':20,'PHI':21,'UTA':22,
             'PIT':23,'STL':24,'SJS':25,'TBL':26,'TOR':27,'VAN':28,'WSH':29,'VGK':30,'SEA':31}
TEAM_NAME = {v: k for k, v in TRI_TEAM0.items()}
G_COLUMNS = (17, 23, 27, 43)
CLS = {'C': 'F', 'L': 'F', 'R': 'F', 'D': 'D', 'G': 'G'}

def fixm(s):
    try: return s.encode('latin1').decode('utf8')
    except Exception: return s

def norm(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return ''.join(ch for ch in s if ch.isalnum())
