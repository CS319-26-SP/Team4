How to Run Migrations                                                                                                                                                                 
                                                                                                                                                                                        
Via Docker (recommended)
                                                                                                                                                                                        
  # From the project root (Team4/)
                                                                                                                                                                                        
  # 1. Start just the database
  docker compose up -d  postgres                                                                                                                                                         
                  
  # 2. Wait for it to be healthy                                                                                                                                                        
  docker compose exec postgres pg_isready -U postgres
                                                                                                                                                                                        
  # 3. Run migrations inside the backend container
  docker compose run --rm fastapi-app uv run alembic upgrade head

Useful Alembic commands:                                                                                                                                                              
   
  # Check current migration state                                                                                                                                                       
  uv run alembic current

  # See migration history
  uv run alembic history

  # Rollback the Phase 1 migration                                                                                                                                                      
  uv run alembic downgrade 4d6a807db21c
                                                                                                                                                                                        
  # Rollback everything
  uv run alembic downgrade base                                                                                                                                                         
                  
  # Generate SQL without running it (dry run)                                                                                                                                           
  uv run alembic upgrade head --sql


  Known frontend impact: The register form sends full_name and bilkent_id which are no longer stored. The API won't error (Pydantic ignores extra fields) but those values are silently
  dropped. The frontend team should update the form for the new schema. 