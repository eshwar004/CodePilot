
from pydantic_settings import BaseSettings, SettingsConfigDict  

class Settings(BaseSettings):
    database_url : str 
    sql_echo: bool = True

    model_config = SettingsConfigDict(
                    env_file=".env",
                    extra="ignore"
                )

settings = Settings() 
