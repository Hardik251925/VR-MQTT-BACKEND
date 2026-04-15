# ============================================================
# Environment Generator — VR Environment JSON Create Karta Hai
# File: environment_generator.py
# Description: Abhi static JSON deta hai, baad mein AI se generate hoga
# ============================================================

import json
import uuid
from datetime import datetime


class EnvironmentGenerator:
    """
    VR Environment generate karta hai user ke prompt se
    
    Abhi ke liye static JSON return karta hai.
    Future mein AI model se dynamic generation hogi.
    """
    
    def generate_static_environment(self, prompt: str) -> dict:
        """
        Static VR environment JSON create karo
        
        Args:
            prompt: User ka VR environment description
            
        Returns:
            dict: Complete VR environment configuration
        """
        
        environment = {
            "environment_id": str(uuid.uuid4())[:8],
            "prompt": prompt,
            "created_at": datetime.utcnow().isoformat(),
            "version": "1.0",
            
            # Scene Configuration
            "scene": {
                "name": "Generated VR Environment",
                "type": "immersive_3d",
                "skybox": {
                    "type": "gradient",
                    "top_color": "#1a0533",       # Dark purple (upar)
                    "bottom_color": "#0d1b2a",    # Dark blue (neeche)
                    "stars_enabled": True,
                    "stars_density": 0.8,
                },
                "lighting": {
                    "ambient_color": "#2a1f4e",
                    "ambient_intensity": 0.4,
                    "directional_light": {
                        "color": "#ffd699",
                        "intensity": 0.8,
                        "direction": [0.5, -1.0, 0.3],
                    },
                    "point_lights": [
                        {
                            "position": [0, 3, 0],
                            "color": "#7b68ee",
                            "intensity": 1.2,
                            "range": 10.0,
                        },
                        {
                            "position": [5, 2, -3],
                            "color": "#ff6b9d",
                            "intensity": 0.8,
                            "range": 8.0,
                        },
                    ],
                },
                "fog": {
                    "enabled": True,
                    "color": "#1a0533",
                    "density": 0.02,
                    "start_distance": 20.0,
                    "end_distance": 100.0,
                },
            },
            
            # Ground/Terrain
            "terrain": {
                "type": "flat_with_features",
                "material": "grass_mystic",
                "size": [100, 100],
                "features": [
                    {
                        "type": "hill",
                        "position": [20, 0, 15],
                        "scale": [8, 3, 8],
                    },
                    {
                        "type": "water_body",
                        "position": [-10, 0, -5],
                        "radius": 5.0,
                        "depth": 1.5,
                    },
                ],
            },
            
            # 3D Objects jo scene mein honge
            "objects": [
                {
                    "id": "tree_01",
                    "type": "tree",
                    "model": "mystic_tree_01",
                    "position": [3, 0, 5],
                    "rotation": [0, 45, 0],
                    "scale": [1.5, 1.5, 1.5],
                    "interactive": False,
                },
                {
                    "id": "crystal_01",
                    "type": "crystal",
                    "model": "floating_crystal",
                    "position": [0, 2, 0],
                    "rotation": [0, 0, 0],
                    "scale": [0.5, 0.5, 0.5],
                    "interactive": True,
                    "animation": {
                        "type": "float_rotate",
                        "speed": 1.0,
                        "amplitude": 0.3,
                    },
                    "glow": {
                        "color": "#7b68ee",
                        "intensity": 2.0,
                    },
                },
                {
                    "id": "rock_01",
                    "type": "rock",
                    "model": "mossy_rock_large",
                    "position": [-5, 0, 3],
                    "rotation": [0, 120, 0],
                    "scale": [2, 2, 2],
                    "interactive": False,
                },
                {
                    "id": "particle_system_01",
                    "type": "particle_system",
                    "particle_type": "fireflies",
                    "position": [0, 1, 0],
                    "area": [20, 5, 20],
                    "count": 50,
                    "color": "#ffeb3b",
                    "size": 0.05,
                    "speed": 0.5,
                },
                {
                    "id": "meditation_spot",
                    "type": "interaction_zone",
                    "position": [0, 0, 0],
                    "radius": 3.0,
                    "effect": "calming_aura",
                    "audio_zone": "ambient_nature",
                },
            ],
            
            # Audio Configuration
            "audio": {
                "ambient_tracks": [
                    {
                        "name": "forest_ambience",
                        "url": "audio/forest_ambient.ogg",
                        "volume": 0.6,
                        "loop": True,
                    },
                    {
                        "name": "water_flowing",
                        "url": "audio/water_stream.ogg",
                        "volume": 0.4,
                        "loop": True,
                        "spatial": True,
                        "position": [-10, 0, -5],  # Water body ke paas
                    },
                ],
                "music": {
                    "tracks": [
                        {
                            "name": "meditation_track_01",
                            "url": "audio/meditation_01.ogg",
                            "duration_seconds": 1800,  # 30 minutes
                            "volume": 0.5,
                        },
                    ],
                    "crossfade_seconds": 3,
                },
            },
            
            # Player/User spawn settings
            "player": {
                "spawn_position": [0, 1.7, -5],    # 1.7m height (standing)
                "spawn_rotation": [0, 0, 0],         # North face
                "movement": {
                    "enabled": True,
                    "type": "teleport",               # VR mein teleport better
                    "speed": 3.0,
                    "boundary": {
                        "type": "circle",
                        "center": [0, 0, 0],
                        "radius": 40.0,
                    },
                },
                "interactions": {
                    "grab_enabled": True,
                    "point_enabled": True,
                    "menu_gesture": "palm_up",
                },
            },
            
            # Session settings
            "session_config": {
                "show_timer": True,
                "timer_position": "top_center",       # HUD mein upar center
                "show_exit_button": True,
                "comfort_mode": {
                    "vignette_on_move": True,
                    "snap_turn_degrees": 30,
                },
            },
        }
        
        return environment
    
    def validate_environment(self, env_json: dict) -> bool:
        """
        Environment JSON validate karo — required fields check
        
        Args:
            env_json: Environment configuration dict
            
        Returns:
            bool: Valid hai ya nahi
        """
        required_keys = ["environment_id", "scene", "objects", "player"]
        
        for key in required_keys:
            if key not in env_json:
                return False
        
        if "skybox" not in env_json.get("scene", {}):
            return False
        
        if "spawn_position" not in env_json.get("player", {}):
            return False
        
        return True