Project 'basic' created using 

idf.py create-project-from-example "abobija/rc522:basic"

which creates the file  idf_component.yml with the following content:

dependencies:
  abobija/rc522:
    version: '*'

'idf build' downoads the dependency (run idf fullclean if project was builded prior to the component file being created).

